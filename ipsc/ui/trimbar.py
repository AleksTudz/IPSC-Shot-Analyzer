"""Trim bar for the export dialog: the whole run with draggable start / end handles.

Times are taus - seconds from the start beep - which is how the rest of the app talks about a stage.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr as _tr

HANDLE = 9.0


class TrimBar(QWidget):
    """Emits trimChanged(start_tau, end_tau) while either handle is dragged."""

    trimChanged = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(74)
        self.setMouseTracking(True)
        self.lo, self.hi = -2.0, 10.0          # how far the handles may go at all
        self.v0, self.v1 = -2.0, 10.0          # the stretch actually drawn (zoomed to the run)
        self.start, self.end = -2.0, 10.0      # where they are
        self.end_screen = 5.0                  # seconds of result screen drawn after the end handle
        self.cols = np.zeros(0, np.float32)
        self.shots: List[float] = []
        self.drag = None
        self.hover = None

    # ------------------------------------------------------------------ data
    def set_stage(self, lo, hi, start, end, env=None, beep=0.0, shots=(), end_screen=5.0, view=None):
        self.lo, self.hi = float(lo), float(hi)
        self.start, self.end = float(start), float(end)
        self.end_screen = float(end_screen)
        self.shots = [float(s) - beep for s in shots]
        self._env, self._beep = env, beep
        self.set_view(view)
        self._build_wave()
        self.update()

    def set_view(self, view=None):
        """Which stretch of the video is drawn. Default: the run, with room either side."""
        if view is None:
            pad = max(3.0, (self.end - self.start) * 0.3)
            view = (self.start - pad, self.end + pad)
        v0, v1 = max(self.lo, min(view)), min(self.hi, max(view))
        if v1 - v0 < 1.0:
            v1 = min(self.hi, v0 + 1.0)
        self.v0, self.v1 = v0, v1

    def ensure_visible(self, a, b):
        """Widen the drawn stretch so both handles are on the bar."""
        if a < self.v0 - 1e-6 or b > self.v1 + 1e-6:
            pad = max(1.0, (b - a) * 0.15)
            self.set_view((min(a - pad, self.v0), max(b + pad, self.v1)))
            self._build_wave()

    def _build_wave(self):
        env, beep = getattr(self, "_env", None), getattr(self, "_beep", 0.0)
        if env is not None and len(env):
            n = 1100
            i0 = max(0, int((beep + self.v0) * 1000))
            i1 = min(len(env), max(i0 + 10, int((beep + self.v1) * 1000)))
            seg = env[i0:i1]
            k = max(1, seg.size // n)
            m = seg[: seg.size // k * k].reshape(-1, k).max(axis=1) if seg.size >= k else seg
            top = float(np.percentile(m, 99.5)) if m.size else 1.0
            self.cols = np.sqrt(np.clip(m / (top or 1.0), 0, 1)).astype(np.float32)
        else:
            self.cols = np.zeros(0, np.float32)

    def set_end_screen(self, seconds: float):
        self.end_screen = float(seconds)
        self.update()

    # -------------------------------------------------------------- geometry
    def _span(self) -> float:
        """Seconds across the whole bar: the video plus the result screen that follows it."""
        return max(0.5, (self.v1 - self.v0) + self.end_screen)

    def _bar(self) -> QRectF:
        return QRectF(HANDLE, 16, max(10.0, self.width() - 2 * HANDLE), self.height() - 34)

    def t2x(self, t: float) -> float:
        r = self._bar()
        return r.left() + (t - self.v0) / self._span() * r.width()

    def x2t(self, x: float) -> float:
        r = self._bar()
        return self.v0 + (x - r.left()) / max(1.0, r.width()) * self._span()

    # ----------------------------------------------------------------- paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._bar()
        x_lo, x_hi = self.t2x(self.v0), self.t2x(self.v1)
        x_s, x_e = self.t2x(self.start), self.t2x(self.end)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(22, 25, 31))
        p.drawRoundedRect(r, 4, 4)

        # waveform across the video part only
        if self.cols.size:
            w = max(1, int(x_hi - x_lo))
            idx = (np.arange(w) * self.cols.size / w).astype(int)
            mid, hh = r.center().y(), r.height() / 2 - 4
            for i, v in enumerate(self.cols[idx]):
                x = x_lo + i
                inside = x_s <= x <= x_e
                p.setPen(QPen(QColor(78, 120, 160) if inside else QColor(60, 68, 80), 1))
                if v > 0.02:
                    p.drawLine(int(x), int(mid - v * hh), int(x), int(mid + v * hh))

        # the part that is cut away
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        if x_s > x_lo:
            p.fillRect(QRectF(x_lo, r.top(), x_s - x_lo, r.height()), QColor(0, 0, 0, 125))
        if x_hi > x_e:
            p.fillRect(QRectF(x_e, r.top(), x_hi - x_e, r.height()), QColor(0, 0, 0, 125))

        # the result screen that follows
        if self.end_screen > 0:
            er = QRectF(x_e, r.top(), self.t2x(self.v1 + self.end_screen) - x_e, r.height())
            p.setBrush(QColor(201, 169, 110, 55))
            p.setPen(QPen(QColor(201, 169, 110, 150), 1))
            p.drawRect(er)
            f = QFont(self.font())
            f.setPointSizeF(8.5)
            p.setFont(f)
            p.setPen(QColor(222, 198, 150))
            if er.width() > 70:
                p.drawText(er, Qt.AlignCenter, _tr("result screen {0:.1f} s", self.end_screen))

        # beep and shots
        for s in self.shots:
            if self.v0 <= s <= self.v1:
                x = self.t2x(s)
                p.setPen(QPen(QColor(229, 72, 77, 190), 1))
                p.drawLine(int(x), int(r.top() + 2), int(x), int(r.top() + 10))
        if self.v0 <= 0 <= self.v1:
            p.setPen(QPen(QColor(70, 200, 110), 2))
            p.drawLine(int(self.t2x(0)), int(r.top()), int(self.t2x(0)), int(r.bottom()))

        # handles
        for x, name in ((x_s, "start"), (x_e, "end")):
            on = self.drag == name or self.hover == name
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.drawLine(int(x), int(r.top() - 3), int(x), int(r.bottom() + 3))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255) if on else QColor(222, 226, 233))
            p.drawRoundedRect(QRectF(x - HANDLE / 2, r.top() - 6, HANDLE, 12), 2, 2)

        f = QFont(self.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.setPen(QColor(170, 180, 195))
        p.drawText(QRectF(0, self.height() - 16, self.width(), 14), Qt.AlignLeft,
                   _tr("start {0:+.2f} s", self.start))
        p.drawText(QRectF(0, self.height() - 16, self.width(), 14), Qt.AlignHCenter,
                   _tr("kept {0:.2f} s of video", self.end - self.start))
        p.drawText(QRectF(0, self.height() - 16, self.width(), 14), Qt.AlignRight,
                   _tr("action ends {0:+.2f} s", self.end))
        p.end()

    # ----------------------------------------------------------------- mouse
    def _near(self, x) -> Optional[str]:
        ds, de = abs(x - self.t2x(self.start)), abs(x - self.t2x(self.end))
        if min(ds, de) > 14:
            return None
        return "start" if ds <= de else "end"

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag = self._near(e.position().x()) or (
                "start" if e.position().x() < (self.t2x(self.start) + self.t2x(self.end)) / 2 else "end")
            self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if not self.drag:
            self.hover = self._near(x)
            self.setCursor(Qt.SizeHorCursor if self.hover else Qt.ArrowCursor)
            self.update()
            return
        t = max(self.lo, min(self.v1, self.x2t(x)))
        if self.drag == "start":
            self.start = min(t, self.end - 0.2)
        else:
            self.end = max(t, self.start + 0.2)
        self.update()
        self.trimChanged.emit(self.start, self.end)

    def mouseReleaseEvent(self, _):
        self.drag = None
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()
