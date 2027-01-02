"""Review bangs: a zoomed strip of the gun around every bang, answered with one key.

On real head-cam footage the most reliable sign of a shot is what a person sees in a split
second: the slide cycling (one blurred frame, often with brass) and the muzzle flip. Bangs from
neighbouring bays can be just as loud, and 24-30 fps video smears the recoil too much for
reliable automatic detection - so the app does the legwork and you make the call:

  S = shot   N = not a shot   ← / → = previous / next   Enter = done
"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QVBoxLayout)

from .. import applog
from ..i18n import tr as _tr
from ..media import grab_strip

DEFAULT_CROP = (0.29, 0.36, 0.42, 0.64)   # lower middle of the frame: where the gun is on a head cam
BEFORE, AFTER = 3, 1                       # frames shown before / after the bang (picture often leads sound)


def _crop_for(track) -> Tuple[float, float, float, float]:
    """Use the gun area the user drew, widened a little; else the default lower-middle area."""
    r = getattr(track, "gun_roi", None)
    if not r:
        return DEFAULT_CROP
    x, y, w, h = r
    pad_w, pad_h = w * 0.25, h * 0.25
    x0, y0 = max(0.0, x - pad_w), max(0.0, y - pad_h)
    x1, y1 = min(1.0, x + w + pad_w), min(1.0, y + h + pad_h)
    return x0, y0, x1 - x0, y1 - y0


class _Loader(QObject):
    loaded = Signal(int, object)

    def __init__(self, path, times, fps, crop):
        super().__init__()
        self.path, self.times, self.fps, self.crop = path, times, fps, crop
        self.order: List[int] = list(range(len(times)))
        self.stop = False
        self.lock = threading.Lock()
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def prioritise(self, i: int):
        """Load bang i and the next few first (the user is looking at them)."""
        with self.lock:
            first = [k for k in range(i, i + 4) if k in self.order]
            self.order = first + [k for k in self.order if k not in first]

    def _run(self):
        while not self.stop:
            with self.lock:
                if not self.order:
                    return
                i = self.order.pop(0)
            try:
                strip = grab_strip(self.path, self.times[i], self.fps, BEFORE, AFTER, self.crop, width=380)
            except Exception:  # noqa: BLE001
                applog.quiet("the pictures of a bang couldn't be read")
                strip = []
            self.loaded.emit(i, strip)


class ReviewDialog(QDialog):
    def __init__(self, track, fps: float, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Review bangs – is it a shot?"))
        self.track, self.fps = track, fps
        beep = track.beep_time or 0.0
        items = [(t, True) for t in track.shots if t >= beep] + [(t, False) for t in track.rejected if t >= beep]
        items.sort()
        self.times = [t for t, _ in items]
        self.answer: Dict[int, bool] = {i: s for i, (_, s) in enumerate(items)}
        self.original = dict(self.answer)
        self.strips: Dict[int, list] = {}
        self.i = 0

        lay = QVBoxLayout(self)
        intro = QLabel(_tr("Look for the <b>slide cycling</b> (one blurred frame, often with brass flying) and the "
                       "<b>muzzle flip</b>. A gun that only moves or swings stays sharp. The red frame is where "
                       "the bang is; the picture is often a frame ahead of the sound."))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.pic = QLabel(_tr("Loading…"))
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumSize(1000, 300)
        self.pic.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        lay.addWidget(self.pic, 1)
        self.info = QLabel()
        self.info.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.info)

        row = QHBoxLayout()
        self.b_prev = QPushButton(_tr("◀ Previous  [←]"))
        self.b_shot = QPushButton(_tr("Shot  [S]"))
        self.b_not = QPushButton(_tr("Not a shot  [N]"))
        self.b_next = QPushButton(_tr("Next ▶  [→]"))
        for b in (self.b_prev, self.b_shot, self.b_not, self.b_next):
            b.setFocusPolicy(Qt.NoFocus)
            row.addWidget(b)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Done"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

        self.b_prev.clicked.connect(lambda: self.go(self.i - 1))
        self.b_next.clicked.connect(lambda: self.go(self.i + 1))
        self.b_shot.clicked.connect(lambda: self.mark(True))
        self.b_not.clicked.connect(lambda: self.mark(False))
        for key, fn in (("S", lambda: self.mark(True)), ("N", lambda: self.mark(False)),
                        ("Right", lambda: self.go(self.i + 1)), ("Left", lambda: self.go(self.i - 1)),
                        ("Return", self.accept)):
            QShortcut(QKeySequence(key), self, activated=fn)

        self.loader = _Loader(track.video_path, self.times, fps, _crop_for(track))
        self.loader.loaded.connect(self._loaded)
        self.resize(1350, 520)
        self.go(0)

    # -------------------------------------------------------------------------------
    def _loaded(self, i, strip):
        self.strips[i] = strip
        if i == self.i:
            self.show_current()

    def go(self, i: int):
        if not self.times:
            self.info.setText(_tr("No bangs to review – run the analysis first."))
            return
        self.i = max(0, min(len(self.times) - 1, i))
        self.loader.prioritise(self.i)
        self.show_current()

    def mark(self, is_shot: bool):
        if not self.times:
            return
        self.answer[self.i] = is_shot
        if self.i < len(self.times) - 1:
            self.go(self.i + 1)
        else:
            self.show_current()

    def show_current(self):
        t = self.times[self.i]
        beep = self.track.beep_time or 0.0
        shot = self.answer[self.i]
        n_shots = sum(self.answer.values())
        changed = sum(1 for k in self.answer if self.answer[k] != self.original[k])
        self.info.setText(_tr("Bang {0} of {1} · {2:.2f} s after the beep · <b style='color:{3}'>{4}</b> · "
                              "{5} shots marked", self.i + 1, len(self.times), t - beep,
                              '#7c7' if shot else '#e88', _tr('SHOT') if shot else _tr('NOT A SHOT'), n_shots)
                          + (_tr(" (rounds fired: {0})", self.track.shooter.rounds_fired) if self.track.shooter.rounds_fired
                             else "") + (_tr(" · {0} changed", changed) if changed else ""))
        self.b_shot.setDefault(shot)
        strip = self.strips.get(self.i)
        if strip is None:
            self.pic.setText(_tr("Loading frames…"))
            return
        if not strip:
            self.pic.setText(_tr("Couldn't read frames here."))
            return
        tiles = []
        k_bang = min(range(len(strip)), key=lambda k: abs(strip[k][0] - t))
        for k, (ft, img) in enumerate(strip):
            img = img.copy()
            if k == k_bang:
                cv2.rectangle(img, (1, 1), (img.shape[1] - 2, img.shape[0] - 2), (40, 40, 230), 4)
            cv2.putText(img, f"{ft - t:+.3f}s", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
            cv2.putText(img, f"{ft - t:+.3f}s", (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            tiles.append(img)
        h = min(x.shape[0] for x in tiles)
        row = np.hstack([x[:h] for x in tiles])
        rgb = cv2.cvtColor(row, cv2.COLOR_BGR2RGB)
        qi = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
        pm = QPixmap.fromImage(qi)
        self.pic.setPixmap(pm.scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.times and self.strips.get(self.i):
            self.show_current()

    def done(self, r):
        self.loader.stop = True
        super().done(r)

    # -------------------------------------------------------------------------------
    def result_lists(self) -> Tuple[List[float], List[float], List[str]]:
        """(shots, rejected, why) after the review. Untouched rejected bangs keep their reason."""
        old_why = {}
        tr = self.track
        for k, t in enumerate(tr.rejected):
            old_why[t] = tr.rejected_why[k] if k < len(tr.rejected_why) else ""
        shots, rej, why = [], [], []
        for k, t in enumerate(self.times):
            if self.answer[k]:
                shots.append(t)
            else:
                rej.append(t)
                why.append(old_why.get(t, "") if not self.original[k] else "review")
        return shots, rej, why
