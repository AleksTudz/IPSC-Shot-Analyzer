"""Where every entry sits on the match's timeline, and what the film looks like at a given moment.

The match window used to offer trimming as two number boxes, which tells you nothing about where a
cut actually lands. A timeline needs two things this module provides: how long each entry runs and
where it starts in the finished film, and a frame from any point in it.

Both are more expensive than they look - a stage's length depends on its lead-in, its run and its
result screen, and a frame of one has to go through the whole overlay - so everything here is
cached per entry and rendered small. Scrubbing has to feel immediate or the timeline is no better
than the number boxes it replaces.
"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import applog
from .i18n import tr as _tr
from . import overlays, transitions
from .match import KIND_CLIP, KIND_STAGE, Entry, Intro, Match, card_words, title_card
from .transitions import Join
from .media import FrameReader, probe
from .models import Project

PREVIEW_H = 360          # tall enough to judge framing, small enough to scrub
CLIP_FALLBACK = 5.0      # assumed length for a clip that cannot be probed


@dataclass
class Slot:
    """One entry's place in the finished film."""
    entry: Optional[Entry]      # None for the title card, which is not an entry
    start: float                # seconds from the beginning of the film
    length: float
    label: str
    kind: str
    join: Optional[Join] = None    # the transition it begins with
    half: float = 0.0              # how long that goes on, either side of the cut
    owner: Optional[Entry] = None  # a stage card: what it introduces

    @property
    def end(self) -> float:
        return self.start + self.length


class Timeline:
    """The running order with real durations. Rebuilt whenever the match changes."""

    def __init__(self, match: Match):
        self.m = match
        self.slots: List[Slot] = []
        self._build()

    def _build(self):
        self.slots = []
        t = 0.0
        if self.m.intro.enabled:
            n = max(0.5, float(self.m.intro.seconds or 4.0))
            self.slots.append(Slot(None, 0.0, n, title_card(self.m).title or _tr("Title card"), "intro"))
            t = n
        for e in self.m.ordered():
            join = e.join
            if e.card.enabled:
                n = max(0.5, float(e.card.seconds or 2.5))
                self.slots.append(Slot(None, t, n, _tr("Card: {0}", e.display()), "card", join, owner=e))
                t, join = t + n, e.card_join
            n = entry_length(e, self.m)
            self.slots.append(Slot(e, t, n, e.display(self.m.base_dir), e.kind, join))
            t += n
        for i, s in enumerate(self.slots):
            if s.join is None or not s.join.on():
                s.join = None
                continue
            sec = s.join.ms / 1000.0
            # at the very start there is nothing before it, so all of it is on this side of the cut
            s.half = min(sec, 0.9 * s.length) if i == 0 else min(sec / 2, 0.45 * s.length, 0.45 * self.slots[i - 1].length)
        end = self.m.closing
        self.close_s = min(end.ms / 1000.0, 0.9 * self.slots[-1].length) if self.slots and end.on() else 0.0

    def mixing(self, i: int, off: float) -> Optional[Tuple[Join, float, int]]:
        """What goes on at this moment of a part: (transition, how far, which part it is with), or None.

        The other part is -1 or +1 away. Outside the film it is the transition's own colour.
        """
        s = self.slots[i]
        if s.join is not None and off < s.half:
            return s.join, off / s.half if i == 0 else 0.5 + 0.5 * off / s.half, -1
        left = s.length - off
        if i == len(self.slots) - 1:
            return (self.m.closing, 1 - left / self.close_s, 1) if left < self.close_s else None
        nxt = self.slots[i + 1]
        if nxt.join is not None and left < nxt.half:
            return nxt.join, 0.5 * (1 - left / nxt.half), 1
        return None

    @property
    def total(self) -> float:
        return self.slots[-1].end if self.slots else 0.0

    def at(self, t: float) -> Tuple[Optional[Slot], float]:
        """The slot covering this moment, and how far into it we are."""
        for s in self.slots:
            if s.start <= t < s.end or (s is self.slots[-1] and t >= s.start):
                return s, max(0.0, min(s.length, t - s.start))
        return (self.slots[0], 0.0) if self.slots else (None, 0.0)

    def slot_for(self, entry: Entry) -> Optional[Slot]:
        return next((s for s in self.slots if s.entry is entry), None)


# --- durations ------------------------------------------------------------
_len_cache: Dict[Tuple[str, float, float, float, float, float], float] = {}


def source_length(entry: Entry, match: Match) -> float:
    """How long the underlying file runs, before any trim."""
    p = entry.abs_path(match.base_dir)
    if not p or not os.path.exists(p):
        return 0.0
    if entry.kind == KIND_CLIP:
        try:
            return float(probe(p).duration or CLIP_FALLBACK)
        except Exception:
            applog.quiet("the length of a stage couldn't be worked out")
            return CLIP_FALLBACK
    return stage_length(p, match, entry.result)


def entry_length(entry: Entry, match: Match) -> float:
    """How long it runs in the film, trim applied."""
    full = source_length(entry, match)
    if entry.kind != KIND_CLIP:
        return full
    start, length = entry.span()
    if full <= 0:
        return length or CLIP_FALLBACK
    start = min(start, max(0.0, full - 0.1))
    return min(length, full - start) if length else max(0.1, full - start)


def stage_length(path: str, match: Match, result: str = "") -> float:
    """A stage's run in the film: lead-in, the run itself, and its result screen."""
    key = ("stage", os.path.getmtime(path) if os.path.exists(path) else 0.0, 0, 0, 0, 0)
    key = (path,) + key[1:] + (result, match.export.preset)
    if key in _len_cache:
        return _len_cache[key]
    try:
        with open(path, encoding="utf-8") as f:
            pr = Project.from_json(f.read())
        from .overlay import Composer
        infos = [probe(t.video_path) for t in pr.tracks[:2 if pr.mode == "sbs" else 1]]
        if result:
            pr.export.end_show = False
        pr.export.preset = match.export.preset or "youtube"
        pr = overlays.for_export(pr)
        lo, _act, hi = Composer(pr, infos).tau_range()
        out = max(0.1, hi - lo)
    except Exception:
        applog.quiet("the length of a film couldn't be read")
        out = 0.0
    _len_cache[key] = out
    return out


def forget(path: str = "") -> None:
    """Drop cached lengths - a stage that was re-analysed is a different length."""
    if not path:
        _len_cache.clear()
        return
    for k in [k for k in _len_cache if k[0] == path]:
        del _len_cache[k]


def fitted(frame: np.ndarray, w: int, h: int) -> np.ndarray:
    """The whole picture on a canvas of this size, with black where it doesn't reach."""
    import cv2
    fh, fw = frame.shape[:2]
    if (fw, fh) == (w, h):
        return frame
    k = min(w / fw, h / fh)
    nw, nh = max(2, int(round(fw * k))), max(2, int(round(fh * k)))
    out = np.zeros((h, w, 3), np.uint8)
    x, y = (w - nw) // 2, (h - nh) // 2
    out[y:y + nh, x:x + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
    return out


# --- frames ---------------------------------------------------------------
class Preview:
    """Frames from anywhere in the film, cached so scrubbing stays responsive."""

    def __init__(self, match: Match, height: int = PREVIEW_H, upright: bool = False):
        self.m = match
        self.upright = upright         # as the film will be, for the export. The window shows the wide picture
        self.h = height
        self._readers: Dict[str, FrameReader] = {}
        self._comps: Dict[tuple, tuple] = {}
        self._edges: Dict[tuple, Optional[np.ndarray]] = {}
        self._behind: Dict[int, Optional[np.ndarray]] = {}

    def close(self):
        for r in self._readers.values():
            try:
                r.close()
            except Exception:
                pass
        self._readers.clear()
        self._comps.clear()
        self._edges.clear()
        self._behind.clear()

    def card(self, entry: Entry) -> Intro:
        """A stage's card with its own words filled in."""
        pr = None
        if entry.kind == KIND_STAGE:
            comp = self._composer(entry.abs_path(self.m.base_dir), entry.result)[0]
            pr = comp.pr if comp is not None else None
        return replace(entry.card, title=card_words(entry.card.title, entry, self.m, pr),
                       subtitle=card_words(entry.card.subtitle, entry, self.m, pr))

    def behind(self, entry: Entry) -> Optional[np.ndarray]:
        """The first picture of what the card introduces, without anything written on it."""
        if entry.card.image_from != "first":
            return None
        if id(entry) not in self._behind:
            got = None
            path = entry.abs_path(self.m.base_dir)
            try:
                if entry.kind == KIND_CLIP:
                    got = self._reader(path).frame_at(entry.span()[0])
                else:
                    comp, rds, lo = self._composer(path, entry.result)
                    got = rds[0].frame_at(comp.src_time(0, lo)) if comp is not None else None
            except Exception:
                applog.quiet("the picture behind a stage card couldn't be read")
            self._behind[id(entry)] = got
        return self._behind[id(entry)]

    def _reader(self, path: str) -> Optional[FrameReader]:
        if path not in self._readers:
            try:
                self._readers[path] = FrameReader(path)
            except Exception:
                applog.quiet("a film couldn't be opened for the match preview")
                return None
        return self._readers[path]

    def _composer(self, path: str, result: str = ""):
        """A stage's composer, built once and kept, rendering small for speed."""
        key = (path, result)
        if key not in self._comps:
            try:
                with open(path, encoding="utf-8") as f:
                    pr = Project.from_json(f.read())
                pr = copy.deepcopy(pr)
                pr.export.max_height = self.h          # preview size, not output size
                pr.export.aspect = ""
                if result:
                    pr.export.end_show = False
                want = self.m.export.preset or "youtube"
                pr.export.preset = "youtube" if overlays.canvas_of(want) and not self.upright else want
                pr = overlays.for_export(pr)
                if self.upright:
                    pr.export.aspect = "9:16"
                from .overlay import Composer
                n = 2 if pr.mode == "sbs" else 1
                infos = [probe(t.video_path) for t in pr.tracks[:n]]
                comp = Composer(pr, infos)
                rds = [self._reader(t.video_path) for t in pr.tracks[:n]]
                self._comps[key] = (comp, rds, comp.tau_range()[0])
            except Exception:
                applog.quiet("a stage couldn't be opened for the match preview")
                self._comps[key] = (None, [], 0.0)
        return self._comps[key]

    def frame(self, timeline: Timeline, t: float) -> Optional[np.ndarray]:
        """A BGR frame of the finished film at this moment, or None if it cannot be made."""
        slot, off = timeline.at(t)
        if slot is None:
            return None
        i = next(n for n, s in enumerate(timeline.slots) if s is slot)
        got = self.part(slot, off)
        said = timeline.mixing(i, off)
        if got is None or said is None:
            return got
        w, h = int(self.h * 16 / 9), self.h
        join, k, side = said
        other = self.edge(timeline, i + side, side < 0, w, h)
        if other is None:
            other = transitions.solid(w, h, join.color if 0 <= i + side < len(timeline.slots) else "#000000", bgr=True)
        mine = fitted(got, w, h)
        return transitions.mix(other, mine, join, k, bgr=True) if side < 0 else transitions.mix(mine, other, join, k, bgr=True)

    def edge(self, timeline: Timeline, i: int, last: bool, w: int, h: int, shape=None) -> Optional[np.ndarray]:
        """The first or the last picture of a part, which is what it stands still on. None outside the film."""
        if not 0 <= i < len(timeline.slots):
            return None
        s = timeline.slots[i]
        who = s.entry or s.owner
        key = (s.kind, id(who), round(s.length, 3), getattr(who, "trim_in", 0.0), last, w, h)
        if key not in self._edges:
            got = self.part(s, max(0.0, s.length - 0.04) if last else 0.0, (w, h))
            self._edges[key] = None if got is None else (shape or fitted)(got, w, h)
        return self._edges[key]

    def part(self, slot: Slot, off: float, size=None) -> Optional[np.ndarray]:
        """One part of the film on its own, without what it goes over into."""
        w, h = size or (int(self.h * 16 / 9), self.h)
        if slot.kind == "intro":
            # the same renderer the export uses, at preview size: what you place is what you get,
            # and scrubbing across the card shows the animation rather than a still of it
            from .intro_card import render_bgr
            n = max(0.5, float(self.m.intro.seconds or 4.0))
            return render_bgr(title_card(self.m), w, h, min(1.0, off / n))
        if slot.kind == "card":
            from .intro_card import render_bgr
            return render_bgr(self.card(slot.owner), w, h, min(1.0, off / max(0.1, slot.length)), back=self.behind(slot.owner))
        e = slot.entry
        path = e.abs_path(self.m.base_dir)
        if not path or not os.path.exists(path):
            return None
        if e.kind == KIND_CLIP:
            rd = self._reader(path)
            if rd is None:
                return None
            start, _ = e.span()
            try:
                return rd.frame_at(start + off)
            except Exception:
                applog.quiet("a card couldn't be drawn in the match preview")
                return None
        comp, rds, lo = self._composer(path, e.result)
        if comp is None:
            return None
        tau = lo + off
        try:
            frames = [r.frame_at(comp.src_time(i, tau)) if r else None for i, r in enumerate(rds)]
            from .overlay import qimage_to_rgb
            return qimage_to_rgb(comp.compose(tau, frames))[:, :, ::-1].copy()
        except Exception:
            applog.quiet("a picture couldn't be drawn in the match preview")
            return None
