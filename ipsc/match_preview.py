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
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from .match import KIND_CLIP, KIND_STAGE, Entry, Match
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
            self.slots.append(Slot(None, 0.0, n, self.m.intro.title or "Title card", "intro"))
            t = n
        for e in self.m.ordered():
            n = entry_length(e, self.m)
            self.slots.append(Slot(e, t, n, e.display(self.m.base_dir), e.kind))
            t += n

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
            return CLIP_FALLBACK
    return stage_length(p, match)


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


def stage_length(path: str, match: Match) -> float:
    """A stage's run in the film: lead-in, the run itself, and its result screen."""
    key = ("stage", os.path.getmtime(path) if os.path.exists(path) else 0.0, 0, 0, 0, 0)
    key = (path,) + key[1:]
    if key in _len_cache:
        return _len_cache[key]
    try:
        with open(path, encoding="utf-8") as f:
            pr = Project.from_json(f.read())
        from .overlay import Composer
        infos = [probe(t.video_path) for t in pr.tracks[:2 if pr.mode == "sbs" else 1]]
        lo, _act, hi = Composer(pr, infos).tau_range()
        out = max(0.1, hi - lo)
    except Exception:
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


# --- frames ---------------------------------------------------------------
class Preview:
    """Frames from anywhere in the film, cached so scrubbing stays responsive."""

    def __init__(self, match: Match, height: int = PREVIEW_H):
        self.m = match
        self.h = height
        self._readers: Dict[str, FrameReader] = {}
        self._comps: Dict[str, tuple] = {}

    def close(self):
        for r in self._readers.values():
            try:
                r.close()
            except Exception:
                pass
        self._readers.clear()
        self._comps.clear()

    def _reader(self, path: str) -> Optional[FrameReader]:
        if path not in self._readers:
            try:
                self._readers[path] = FrameReader(path)
            except Exception:
                return None
        return self._readers[path]

    def _composer(self, path: str):
        """A stage's composer, built once and kept, rendering small for speed."""
        if path not in self._comps:
            try:
                with open(path, encoding="utf-8") as f:
                    pr = Project.from_json(f.read())
                pr = copy.deepcopy(pr)
                pr.export.max_height = self.h          # preview size, not output size
                pr.export.aspect = ""
                from .overlay import Composer
                n = 2 if pr.mode == "sbs" else 1
                infos = [probe(t.video_path) for t in pr.tracks[:n]]
                comp = Composer(pr, infos)
                rds = [self._reader(t.video_path) for t in pr.tracks[:n]]
                self._comps[path] = (comp, rds, comp.tau_range()[0])
            except Exception:
                self._comps[path] = (None, [], 0.0)
        return self._comps[path]

    def frame(self, timeline: Timeline, t: float) -> Optional[np.ndarray]:
        """A BGR frame of the finished film at this moment, or None if it cannot be made."""
        slot, off = timeline.at(t)
        if slot is None:
            return None
        if slot.kind == "intro":
            return self._intro_frame()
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
                return None
        comp, rds, lo = self._composer(path)
        if comp is None:
            return None
        tau = lo + off
        try:
            frames = [r.frame_at(comp.src_time(i, tau)) if r else None for i, r in enumerate(rds)]
            from .overlay import qimage_to_rgb
            return qimage_to_rgb(comp.compose(tau, frames))[:, :, ::-1].copy()
        except Exception:
            return None

    def _intro_frame(self) -> Optional[np.ndarray]:
        import cv2
        w = int(self.h * 16 / 9)
        img = np.zeros((self.h, w, 3), np.uint8)
        img[:] = (15, 11, 8)
        if self.m.intro.image and os.path.exists(self.m.intro.image):
            pic = cv2.imread(self.m.intro.image)
            if pic is not None:
                sc = max(w / pic.shape[1], self.h / pic.shape[0])
                pic = cv2.resize(pic, (int(pic.shape[1] * sc) + 1, int(pic.shape[0] * sc) + 1))
                y, x = (pic.shape[0] - self.h) // 2, (pic.shape[1] - w) // 2
                img = cv2.convertScaleAbs(pic[y:y + self.h, x:x + w], alpha=0.55)
        intro = self.m.intro
        fy = {"top": 0.22, "center": 0.46, "bottom": 0.72}.get(getattr(intro, "text_pos", "center"), 0.46)
        align = getattr(intro, "text_align", "center")

        def put(text, y_frac, scale, colour, thick):
            if not text:
                return
            sc = self.h / scale
            (tw, _th), _ = cv2.getTextSize(text.upper(), cv2.FONT_HERSHEY_DUPLEX, sc, thick)
            x = int(w * 0.07) if align == "left" else (
                int(w * 0.93 - tw) if align == "right" else int((w - tw) / 2))
            cv2.putText(img, text.upper(), (x, int(self.h * y_frac)),
                        cv2.FONT_HERSHEY_DUPLEX, sc, colour, thick, cv2.LINE_AA)

        put(intro.title, fy, 420.0, (235, 235, 240), 2)
        put(intro.subtitle, fy + 0.14, 900.0, (130, 160, 190), 1)
        return img
