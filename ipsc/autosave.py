"""Keeping work safe without the user having to remember to save.

Analysing a stage is expensive - the beep, the shots, every manual correction, the tracking - and
losing it to a crash or a closed window is the worst thing this app can do to someone. So:

* a file that has a name is written on a timer and at the moments that matter (analysis finished, a
  shot corrected by hand, before an export, on close);
* a stage that has never been saved - the dangerous gap, where there is nothing on disk at all -
  gets a recovery copy in the app data dir, offered back on the next launch;
* every write is atomic: a temporary file alongside the target, flushed, then renamed over it, so a
  crash in the middle leaves either the old file or the new one and never half of either;
* the first autosave of a session keeps a .bak of the file as it was opened, so autosave never
  takes away the ability to back out.

The logic here is deliberately free of Qt and of the Project type: it moves text to and from disk
and decides when. That makes it testable on its own, and keeps the editor's own code to a few calls.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from . import applog
from .i18n import tr as _tr
from .folders import data_dir

RECOVERY_DIRNAME = "recovery"
BAK_SUFFIX = ".bak"
STAMP = "%Y-%m-%d %H:%M:%S"


def recovery_dir():
    d = data_dir() / RECOVERY_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def atomic_write(path, text: str) -> None:
    """Write the whole file or none of it.

    A plain open-and-write truncates first, so a crash between the two leaves an empty project
    where the work used to be.
    """
    path = str(path)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _slug(s: str) -> str:
    s = re.sub(r"[^\w\s.-]", "", s, flags=re.U).strip().replace(" ", "_")
    return (s or "untitled")[:60]


@dataclass
class Recovery:
    path: str              # the recovery file itself
    name: str              # what the stage called itself
    origin: str            # the file it belonged to, "" if it never had one
    when: float            # epoch seconds

    def age(self) -> str:
        return time.strftime(STAMP, time.localtime(self.when))

    def text(self) -> str:
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)["body"]


def write_recovery(key: str, name: str, origin: str, body: str) -> str:
    """Stash work that is not safely on disk anywhere else."""
    p = recovery_dir() / f"{_slug(key)}.json"
    atomic_write(p, json.dumps({"name": name, "origin": origin, "when": time.time(), "body": body}))
    return str(p)


def list_recoveries() -> List[Recovery]:
    """Everything stashed and not yet cleared, newest first. Unreadable files are ignored."""
    out = []
    for f in sorted(recovery_dir().glob("*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                d = json.load(fh)
            out.append(Recovery(str(f), d.get("name", "") or _tr("Untitled stage"),
                                d.get("origin", ""), float(d.get("when", 0.0))))
        except (OSError, ValueError, KeyError):
            applog.quiet("a recovery file couldn't be read", major=True)
            continue
    return sorted(out, key=lambda r: r.when, reverse=True)


def clear_recovery(key_or_path: str) -> None:
    p = key_or_path if os.path.isabs(key_or_path) else str(recovery_dir() / f"{_slug(key_or_path)}.json")
    try:
        os.remove(p)
    except OSError:
        pass


class AutoSaver:
    """Decides when to write, and writes. One per open document.

    `body` is a callable returning the document as text, so nothing is serialised until a save is
    actually due. Call `touch()` whenever the document changes; call `tick()` from a timer.
    """

    def __init__(self, body: Callable[[], str], key: str = "", interval: float = 45.0,
                 enabled: bool = True, clock: Callable[[], float] = time.time):
        self.body = body
        self.key = key or "untitled"
        self.interval = float(interval)
        self.enabled = bool(enabled)
        self.path: Optional[str] = None       # where the document really lives, once it does
        self.name = ""
        self._clock = clock
        self._dirty = False
        self._last = clock()
        self._backed_up = False
        self.saved_at: Optional[float] = None
        self.last_error = ""

    # --- state ----------------------------------------------------------
    def set_path(self, path: Optional[str]) -> None:
        """Point at a new file. A document saved under a name no longer needs a recovery copy."""
        if path and self.path != path:
            self._backed_up = False
        self.path = path or None
        if self.path:
            clear_recovery(self.key)

    def touch(self) -> None:
        self._dirty = True

    def clean(self) -> None:
        """The document was saved by other means; nothing outstanding."""
        self._dirty = False
        self.saved_at = self._clock()

    @property
    def dirty(self) -> bool:
        return self._dirty

    def due(self) -> bool:
        return self.enabled and self._dirty and (self._clock() - self._last) >= self.interval

    # --- writing ---------------------------------------------------------
    def _backup_once(self) -> None:
        """Keep the file as it was opened, so autosave never removes the way back."""
        if self._backed_up or not self.path or not os.path.exists(self.path):
            self._backed_up = True
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                atomic_write(self.path + BAK_SUFFIX, f.read())
        except OSError:
            applog.quiet("no backup could be made before autosaving", major=True)
        self._backed_up = True

    def save_now(self, reason: str = "") -> bool:
        """Write wherever this document belongs. False means nothing was written."""
        if not self.enabled and reason != "force":
            return False
        try:
            body = self.body()
        except Exception as e:                       # a broken document must not kill the timer
            applog.quiet("the project couldn't be prepared for autosaving", major=True)
            self.last_error = _tr("could not prepare the project: {0}", e)
            return False
        try:
            if self.path:
                self._backup_once()
                atomic_write(self.path, body)
                clear_recovery(self.key)
            else:
                write_recovery(self.key, self.name, "", body)
        except OSError as e:
            applog.quiet("the autosave couldn't be written", major=True)
            self.last_error = str(e)
            return False
        self.last_error = ""
        self._dirty = False
        self._last = self._clock()
        self.saved_at = self._last
        return True

    def tick(self) -> bool:
        """Called on a timer: writes only if enough has changed and enough time has passed."""
        return self.save_now("timer") if self.due() else False

    def status(self) -> str:
        if not self.enabled:
            return _tr("Autosave off")
        if self.last_error:
            return _tr("Autosave failed: {0}", self.last_error)
        if self.saved_at is None:
            return _tr("Not saved yet") if self._dirty else ""
        where = "" if self.path else _tr(" (recovery copy)")
        return _tr("Saved {0}{1}", time.strftime('%H:%M:%S', time.localtime(self.saved_at)), where)

    def revert_path(self) -> Optional[str]:
        """The .bak of this file as it was opened, if there is one to go back to."""
        if not self.path:
            return None
        p = self.path + BAK_SUFFIX
        return p if os.path.exists(p) else None
