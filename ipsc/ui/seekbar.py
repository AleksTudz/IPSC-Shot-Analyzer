"""Seek bar under the video: the whole clip at a glance (sound, beep, shots, playhead). Click or drag
anywhere to move through the video; the shaded part is what the zoomed timeline below shows."""
from __future__ import annotations

import time
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget


def _fmt(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 60)}:{t % 60:04.1f}"


class SeekBar(QWidget):
    seekRequested = Signal(float)       # while dragging (throttled) and on release
    dragStarted = Signal()
    dragFinished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(38)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.duration = 1.0
        self.cols = np.zeros(0, np.float32)
        self.beep: Optional[float] = None
        self.shots: List[float] = []
        self.stop: Optional[float] = None
        self.playhead = 0.0
        self.window = (0.0, 0.0)
        self.hover: Optional[float] = None
        self._drag = False
        self._last_emit = 0.0
        self._bg = None
        self._bg_key = None

    # ------------------------------------------------------------------ data
    def set_audio(self, env: np.ndarray, duration: float):
        """env: peak per ms (as for the timeline)."""
        self.duration = max(float(duration), 0.1)
        n = 1500
        if env is not None and env.size:
            k = max(1, env.size // n)
            m = env[: env.size // k * k].reshape(-1, k).max(axis=1)
            top = float(np.percentile(m, 99.5)) or 1.0
            self.cols = np.sqrt(np.clip(m / top, 0, 1)).astype(np.float32)
        else:
            self.cols = np.zeros(0, np.float32)
        self._bg_key = None
        self.update()

    def set_markers(self, beep, shots, stop):
        self.beep, self.shots, self.stop = beep, list(shots), stop
        self.update()

    def set_playhead(self, t: float, window=None):
        if window is not None:
            self.window = window
        if not self._drag:
            self.playhead = t
        self.update()

    # -------------------------------------------------------------- geometry
    def _bar(self) -> QRectF:
        return QRectF(4, 4, self.width() - 8 - 118, self.height() - 8)

    def t2x(self, t: float) -> float:
        r = self._bar()
        return r.left() + max(0.0, min(1.0, t / self.duration)) * r.width()

    def x2t(self, x: float) -> float:
        r = self._bar()
        return max(0.0, min(self.duration, (x - r.left()) / max(1.0, r.width()) * self.duration))

    # ----------------------------------------------------------------- paint
    def _paint_bg(self):
        r = self._bar()
        pm = QPixmap(self.size())
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(22, 25, 31))
        p.drawRoundedRect(r, 4, 4)
        if self.cols.size:
            p.setPen(QPen(QColor(78, 120, 160), 1))
            mid, h = r.center().y(), r.height() / 2 - 3
            w = int(r.width())
            idx = (np.arange(w) * self.cols.size / max(1, w)).astype(int)
            for x, v in enumerate(self.cols[idx]):
                if v > 0.02:
                    p.drawLine(int(r.left()) + x, int(mid - v * h), int(r.left()) + x, int(mid + v * h))
        p.end()
        return pm

    def paintEvent(self, _):
        key = (self.width(), self.height(), id(self.cols))
        if self._bg_key != key:
            self._bg, self._bg_key = self._paint_bg(), key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._bg)
        r = self._bar()
        # part shown in the zoomed timeline
        w0, w1 = self.window
        if w1 > w0 and (w1 - w0) < self.duration * 0.98:
            p.fillRect(QRectF(self.t2x(w0), r.top(), max(2.0, self.t2x(w1) - self.t2x(w0)), r.height()),
                       QColor(201, 169, 110, 38))
        # played part
        p.fillRect(QRectF(r.left(), r.bottom() - 3, self.t2x(self.playhead) - r.left(), 3), QColor(201, 169, 110))
        # markers
        if self.stop is not None:
            p.fillRect(QRectF(self.t2x(self.stop), r.top(), self.width(), r.height()), QColor(0, 0, 0, 90))
        p.setPen(QPen(QColor(229, 72, 77), 1))
        for s in self.shots:
            x = self.t2x(s)
            p.drawLine(int(x), int(r.top() + 2), int(x), int(r.top() + 9))
        if self.beep is not None:
            p.setPen(QPen(QColor(70, 200, 110), 2))
            x = self.t2x(self.beep)
            p.drawLine(int(x), int(r.top()), int(x), int(r.bottom()))
        if self.hover is not None and not self._drag:
            p.setPen(QPen(QColor(255, 255, 255, 70), 1))
            x = self.t2x(self.hover)
            p.drawLine(int(x), int(r.top()), int(x), int(r.bottom()))
        # playhead + handle
        x = self.t2x(self.playhead)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawLine(int(x), int(r.top()), int(x), int(r.bottom()))
        p.setBrush(QColor(255, 255, 255))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(x - 5, r.bottom() - 6, 10, 10))
        # time
        f = QFont(self.font())
        f.setPointSizeF(max(9.0, f.pointSizeF()))
        p.setFont(f)
        p.setPen(QColor(220, 224, 232))
        shown = self.hover if (self.hover is not None and not self._drag) else self.playhead
        text = f"{_fmt(shown)} / {_fmt(self.duration)}"
        p.drawText(QRectF(r.right() + 6, 0, 112, self.height()), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()

    # ----------------------------------------------------------------- mouse
    def _emit(self, t, force=False):
        now = time.perf_counter()
        if force or now - self._last_emit > 0.035:      # ~30 picture updates a second while dragging
            self._last_emit = now
            self.seekRequested.emit(t)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self._drag = True
        self.dragStarted.emit()
        self.playhead = self.x2t(e.position().x())
        self._emit(self.playhead, force=True)
        self.update()

    def mouseMoveEvent(self, e):
        t = self.x2t(e.position().x())
        if self._drag:
            self.playhead = t
            self._emit(t)
        else:
            self.hover = t if self._bar().contains(e.position()) else None
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self.playhead = self.x2t(e.position().x())
            self._emit(self.playhead, force=True)
            self.dragFinished.emit()
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()
