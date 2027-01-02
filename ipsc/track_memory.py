"""What the tracker remembers about a shooter between videos.

A shooter wears the same thing all day. Having pointed at them once on stage one, there is
no reason to point at them again on stage two - the colours that identified them then will
identify them now. This keeps those colours, per shooter, and hands them back when the same
shooter turns up again.

It is the same idea as locking the model within a run, carried one level up: within a stage
the model never drifts, and between stages it is remembered rather than relearned. Nothing
here is inferred - a profile is only written after a stage that actually tracked, and the
shooter's own name is the key.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from . import applog
from .folders import data_dir

STORE = "track_memory.json"
MAX_SHOOTERS = 200
KEEP_SIGHTINGS = 8        # recent stages kept per shooter; older ones are folded into the mean


def shooter_key(sh) -> str:
    name = f"{getattr(sh, 'first_name', '').strip()} {getattr(sh, 'last_name', '').strip()}".strip()
    return name.casefold()


class TrackMemory:
    """Per-shooter appearance, kept on disk between sessions."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_dir() / STORE
        self.people: Dict[str, dict] = {}
        if self.path.exists():
            try:
                self.people = json.loads(self.path.read_text(encoding="utf8")).get("people", {})
            except Exception:
                applog.quiet("what was learned about shooters couldn't be read", major=True)
                self.people = {}

    # -- reading ------------------------------------------------------------
    def profile(self, sh) -> Optional[dict]:
        """What is known about this shooter, or None if they are new."""
        return self.people.get(shooter_key(sh)) or None

    def hist(self, sh) -> Optional[np.ndarray]:
        """Their colour histogram, averaged over the stages they have been tracked on."""
        p = self.profile(sh)
        if not p or not p.get("hist"):
            return None
        a = np.array(p["hist"], dtype=np.float32)
        tot = float(a.sum())
        return (a / tot) if tot > 1e-9 else None

    def height(self, sh) -> float:
        """How tall they came out on screen last time, as a fraction of the frame. 0 if unknown."""
        p = self.profile(sh)
        return float(p.get("height", 0.0)) if p else 0.0

    # -- writing ------------------------------------------------------------
    def remember(self, sh, hist: np.ndarray, height: float, shape: Optional[List[int]] = None) -> None:
        """Keep what a stage learned about this shooter.

        The stored histogram is a running mean over the stages they have been seen on, so one
        stage shot into the sun does not become who they are.
        """
        key = shooter_key(sh)
        if not key or hist is None or not np.isfinite(hist).all():
            return
        h = np.asarray(hist, dtype=np.float32).ravel()
        tot = float(h.sum())
        if tot <= 1e-9:
            return
        h = h / tot
        old = self.people.get(key)
        if old and old.get("hist") and len(old["hist"]) == len(h):
            n = int(old.get("seen", 1))
            keep = min(n, KEEP_SIGHTINGS)
            h = (np.array(old["hist"], dtype=np.float32) * keep + h) / (keep + 1)
            seen = n + 1
            height = (float(old.get("height", height)) * keep + float(height)) / (keep + 1)
        else:
            seen = 1
        self.people[key] = {"hist": [round(float(v), 7) for v in h],
                            "shape": list(shape or old.get("shape", []) if old else (shape or [])),
                            "height": round(float(height), 5), "seen": seen, "at": int(time.time())}
        self._trim()
        self._save()

    def forget(self, sh=None) -> None:
        if sh is None:
            self.people = {}
        else:
            self.people.pop(shooter_key(sh), None)
        self._save()

    def _trim(self) -> None:
        if len(self.people) <= MAX_SHOOTERS:
            return
        for k, _v in sorted(self.people.items(), key=lambda kv: kv[1].get("at", 0))[:len(self.people) - MAX_SHOOTERS]:
            self.people.pop(k, None)

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 1, "people": self.people}), encoding="utf8")
            tmp.replace(self.path)
        except OSError:
            applog.quiet("what was learned about shooters couldn't be saved", major=True)
