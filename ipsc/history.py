"""Undo and redo for everything that changes a stage or a match, small enough to keep on disk.

The obvious way - deep-copy the whole project on every edit - costs about 30 kB a step once a track
carries a movement trace, so a session's history would dwarf the project itself and make every save
slow. Instead each step records only the fields that actually changed, in both directions:

    correcting one shot  ->  {"tracks": {"0": {"shots": [...]}}}

a few hundred bytes rather than tens of kilobytes, which is what makes it affordable to write the
history into the file alongside the work.

What is persisted is everything since the last *deliberate* save. Autosave writes constantly, so if
it counted, the stored history would always be empty; a manual save is the point the user means by
"this is the version I want", and undo past it is what they would expect to lose.

The state this works on is a plain JSON-compatible dict - whatever `Project.to_json` produces, minus
the history itself. Nothing here imports Project, so it serves a match equally well.
"""
from __future__ import annotations

import base64
import copy
import gzip
import json
from dataclasses import dataclass, field
from . import applog
from .i18n import N_
from typing import Any, Dict, List, Optional, Tuple

MAX_STEPS = 200          # tiny steps, so this is generous; still a hard stop on runaway growth
LIST_KEYS = ("tracks",)  # lists of dicts worth diffing element by element rather than wholesale


def _gz(text: str) -> str:
    return base64.b64encode(gzip.compress(text.encode("utf-8"), 6)).decode("ascii")


def _ungz(blob: str) -> str:
    return gzip.decompress(base64.b64decode(blob.encode("ascii"))).decode("utf-8")


def _diff_dicts(old: Dict[str, Any], new: Dict[str, Any]) -> Tuple[dict, dict]:
    """Fields that differ, as (what they were, what they became)."""
    before, after = {}, {}
    for k in set(old) | set(new):
        a, b = old.get(k, None), new.get(k, None)
        if a != b:
            before[k], after[k] = copy.deepcopy(a), copy.deepcopy(b)
    return before, after


def diff(old: Dict[str, Any], new: Dict[str, Any]) -> Tuple[dict, dict]:
    """A patch each way between two project states.

    Top level is compared key by key. The lists in LIST_KEYS are compared element by element and
    then field by field, so correcting one shot on one shooter does not store the other shooter's
    trace as well. Everything else that differs is stored whole - simple, and never wrong.
    """
    before, after = {}, {}
    for k in set(old) | set(new):
        a, b = old.get(k, None), new.get(k, None)
        if a == b:
            continue
        if k in LIST_KEYS and isinstance(a, list) and isinstance(b, list):
            bl, al = {}, {}
            if len(a) != len(b):
                bl["_len"], al["_len"] = len(a), len(b)
            for i in range(max(len(a), len(b))):
                ea = a[i] if i < len(a) else None
                eb = b[i] if i < len(b) else None
                if ea == eb:
                    continue
                if isinstance(ea, dict) and isinstance(eb, dict):
                    fb, fa = _diff_dicts(ea, eb)
                    if fb or fa:
                        bl[str(i)], al[str(i)] = fb, fa
                else:
                    bl[str(i)], al[str(i)] = copy.deepcopy(ea), copy.deepcopy(eb)
            if bl or al:
                before[k], after[k] = bl, al
        else:
            before[k], after[k] = copy.deepcopy(a), copy.deepcopy(b)
    return before, after


def apply_patch(state: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """A new state with the patch applied. The state passed in is not touched."""
    out = copy.deepcopy(state)
    for k, v in patch.items():
        if k in LIST_KEYS and isinstance(v, dict):
            lst = list(out.get(k) or [])
            for idx, fields in v.items():
                if idx == "_len":
                    continue        # applied last: truncating first would let the loop re-grow it
                i = int(idx)
                while len(lst) <= i:
                    lst.append({})
                if isinstance(fields, dict) and isinstance(lst[i], dict):
                    el = dict(lst[i])
                    for fk, fv in fields.items():
                        if fv is None and fk not in el:
                            continue
                        el[fk] = copy.deepcopy(fv)
                    lst[i] = el
                else:
                    lst[i] = copy.deepcopy(fields)
            if "_len" in v:                     # now settle the length
                n = int(v["_len"])
                lst = lst[:n] + [{} for _ in range(max(0, n - len(lst)))]
            out[k] = lst
        elif v is None and k not in state:
            out.pop(k, None)
        else:
            out[k] = copy.deepcopy(v)
    return out


@dataclass
class Edit:
    label: str
    before: dict
    after: dict

    def size(self) -> int:
        return len(json.dumps([self.before, self.after]))


@dataclass
class History:
    """A stack of edits with a cursor, and a mark for the last deliberate save."""
    steps: List[Edit] = field(default_factory=list)
    cursor: int = 0           # how many steps are applied; undo moves it down, redo up
    saved_at: int = 0         # cursor position at the last manual save

    # --- recording -------------------------------------------------------
    def push(self, old: Dict[str, Any], new: Dict[str, Any], label: str = "") -> bool:
        """Record a change. False when nothing actually differed."""
        before, after = diff(old, new)
        if not before and not after:
            return False
        del self.steps[self.cursor:]          # a new edit discards anything that was redoable
        self.steps.append(Edit(label or "edit", before, after))
        self.cursor = len(self.steps)
        if len(self.steps) > MAX_STEPS:
            drop = len(self.steps) - MAX_STEPS
            del self.steps[:drop]
            self.cursor -= drop
            self.saved_at = max(0, self.saved_at - drop)
        return True

    # --- moving ----------------------------------------------------------
    def can_undo(self) -> bool:
        return self.cursor > 0

    def can_redo(self) -> bool:
        return self.cursor < len(self.steps)

    def undo_label(self) -> str:
        return self.steps[self.cursor - 1].label if self.can_undo() else ""

    def redo_label(self) -> str:
        return self.steps[self.cursor].label if self.can_redo() else ""

    def undo(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.can_undo():
            return None
        self.cursor -= 1
        return apply_patch(state, self.steps[self.cursor].before)

    def redo(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.can_redo():
            return None
        out = apply_patch(state, self.steps[self.cursor].after)
        self.cursor += 1
        return out

    # --- saving ----------------------------------------------------------
    def mark_saved(self) -> None:
        """Called on a deliberate save: everything up to here is on disk as the user wanted it."""
        self.saved_at = self.cursor

    @property
    def unsaved(self) -> int:
        return abs(self.cursor - self.saved_at)

    def since_save(self) -> "History":
        """Just the steps either side of the save mark - what gets written to the file.

        Undo past a deliberate save is what the user expects to give up by saving, and keeping only
        this makes the stored history small however long the session ran.
        """
        lo, hi = min(self.cursor, self.saved_at), max(self.cursor, self.saved_at)
        return History(steps=[copy.deepcopy(s) for s in self.steps[lo:hi]],
                       cursor=self.cursor - lo, saved_at=self.saved_at - lo)

    # --- persistence -----------------------------------------------------
    def to_blob(self) -> str:
        """Compressed, so it costs little even when a step had to store something large."""
        h = self.since_save()
        if not h.steps:
            return ""
        return _gz(json.dumps({"c": h.cursor, "s": h.saved_at,
                               "e": [[e.label, e.before, e.after] for e in h.steps]}))

    @staticmethod
    def from_blob(blob: str) -> "History":
        if not blob:
            return History()
        try:
            d = json.loads(_ungz(blob))
            return History(steps=[Edit(a, b, c) for a, b, c in d.get("e", [])],
                           cursor=int(d.get("c", 0)), saved_at=int(d.get("s", 0)))
        except Exception:
            applog.quiet("the saved undo history couldn't be read", major=True)
            return History()                   # a damaged history must never block opening the work
