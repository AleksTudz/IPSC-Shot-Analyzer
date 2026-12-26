"""Zoomable waveform timeline with draggable beep / shot / stop markers."""
from __future__ import annotations

import math
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPolygonF, QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..i18n import tr as _tr

BEEP_C = QColor("#2ecc71")
SHOT_C = QColor("#ff4040")
WEAK_C = QColor("#ff9f1c")
SEL_C = QColor("#ffe14d")
STOP_C = QColor("#ff7b00")
HEAD_C = QColor("#ffffff")


class Timeline(QWidget):
    seekRequested = Signal(float)
    shotSelected = Signal(int)
    shotMoved = Signal(int, float)
    beepMoved = Signal(float)
    stopMoved = Signal(float)
    addShotRequested = Signal(float)
    restoreRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.env = np.zeros(0, np.float32)   # peak per ms
        self.duration = 1.0
        self.beep: Optional[float] = None
        self.shots: List[float] = []
        self.conf: List[float] = []
        self.stop: Optional[float] = None
        self.rejected: List[float] = []
        self.bangs = np.zeros(0)             # every bang in the sound (small ticks; . and , step through them)
        self.selected = -1
        self.playhead = 0.0
        self.v0, self.v1 = 0.0, 1.0
        self._drag = None        # ("shot", i) / ("beep",) / ("stop",) / ("seek",) / ("pan", x, v0, v1)

    # ------------------------------------------------------------------ data
    def set_audio(self, env: np.ndarray, duration: float):
        self.env = env
        self.duration = max(duration, 0.1)
        self.v0, self.v1 = 0.0, self.duration
        self.update()

    def set_markers(self, beep, shots, conf, stop, selected=-1, rejected=(), rejected_label="✕ ignored"):
        self.beep, self.shots, self.conf, self.stop = beep, list(shots), list(conf), stop
        self.rejected = list(rejected)
        self.rejected_label = rejected_label
        self.selected = selected
        self.update()

    def set_bangs(self, bangs):
        self.bangs = np.asarray(bangs if bangs is not None else [], float)
        self.update()

    def set_playhead(self, t: float):
        self.playhead = t
        # keep playhead visible while playing
        span = self.v1 - self.v0
        if t > self.v1 or t < self.v0:
            self.v0 = max(0.0, t - span * 0.1)
            self.v1 = self.v0 + span
        self.update()

    def zoom_to_course(self):
        if self.beep is None:
            self.v0, self.v1 = 0.0, self.duration
        else:
            end = max([s for s in self.shots] + [self.beep + 2.0])
            if self.stop is not None:
                end = min(end, self.stop) if self.stop > self.beep else end
            self.v0 = max(0.0, self.beep - 0.6)
            self.v1 = min(self.duration, end + 0.8)
        self.update()

    # ------------------------------------------------------------- geometry
    def _wave_rect(self) -> QRectF:
        return QRectF(0, 22, self.width(), self.height() - 40)

    def t2x(self, t: float) -> float:
        return (t - self.v0) / max(1e-9, self.v1 - self.v0) * self.width()

    def x2t(self, x: float) -> float:
        return self.v0 + x / max(1, self.width()) * (self.v1 - self.v0)

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _):
        # waveform + ruler only change when the view changes: draw them once into a cached pixmap
        key = (self.v0, self.v1, self.width(), self.height(), id(self.env), self.beep)
        if getattr(self, "_bg_key", None) != key:
            self._bg = QPixmap(self.size())
            bp = QPainter(self._bg)
            self._paint_background(bp)
            bp.end()
            self._bg_key = key
        p = QPainter(self)
        p.drawPixmap(0, 0, self._bg)
        self._paint_markers(p)
        p.end()

    def _paint_background(self, p: QPainter):
        p.fillRect(self.rect(), QColor(22, 24, 30))
        wr = self._wave_rect()
        p.fillRect(wr, QColor(30, 33, 41))
        W = self.width()

        # waveform
        if self.env.size:
            ms0 = int(max(0, self.v0 * 1000))
            ms1 = int(min(len(self.env), self.v1 * 1000))
            if ms1 > ms0 + 1:
                seg = self.env[ms0:ms1]
                cols = min(W, seg.size)
                edges = np.linspace(0, seg.size, cols + 1).astype(int)
                edges = np.clip(edges[:-1], 0, seg.size - 1)
                peaks = np.maximum.reduceat(seg, edges)
                x_scale = (self.t2x(ms1 / 1000) - self.t2x(ms0 / 1000)) / max(1, cols)
                x_off = self.t2x(ms0 / 1000)
                mid = wr.center().y()
                half = wr.height() / 2 - 2
                p.setPen(QPen(QColor(90, 160, 220), 1))
                # sqrt for visibility of quiet stuff
                vals = np.sqrt(np.clip(peaks, 0, 1))
                for i, v in enumerate(vals):
                    x = x_off + i * x_scale
                    h = v * half
                    p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))

        # time ruler
        span = self.v1 - self.v0
        step = 10 ** math.floor(math.log10(max(span / 8, 1e-3)))
        for m in (1, 2, 5, 10):
            if span / (step * m) <= 12:
                step *= m
                break
        p.setFont(QFont("", 8))
        rel0 = self.beep if self.beep is not None else 0.0
        t = math.ceil((self.v0 - rel0) / step) * step
        while rel0 + t <= self.v1:
            x = self.t2x(rel0 + t)
            p.setPen(QColor(70, 74, 86))
            p.drawLine(QPointF(x, wr.top()), QPointF(x, wr.bottom()))
            p.setPen(QColor(160, 160, 170))
            p.drawText(QPointF(x + 2, self.height() - 4), f"{t:.2f}" if step < 1 else f"{t:.0f}s")
            t += step

    def _paint_markers(self, p: QPainter):
        wr = self._wave_rect()
        W = self.width()
        p.setFont(QFont("", 8))
        # every bang: small ticks under the ruler
        if self.bangs.size:
            vis = self.bangs[(self.bangs >= self.v0) & (self.bangs <= self.v1)]
            if vis.size < 600:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(205, 212, 224, 200))
                y = wr.top()
                for b in vis:
                    x = self.t2x(b)
                    p.drawPolygon(QPolygonF([QPointF(x - 3.5, y - 7), QPointF(x + 3.5, y - 7), QPointF(x, y)]))
                p.setBrush(Qt.NoBrush)
        # stop region
        if self.stop is not None:
            x = self.t2x(self.stop)
            p.fillRect(QRectF(x, wr.top(), W - x, wr.height()), QColor(0, 0, 0, 120))
            p.setPen(QPen(STOP_C, 2, Qt.DashLine))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            p.drawText(QPointF(x + 3, 12), _tr("LAST SHOT CUT-OFF"))

        # beep
        if self.beep is not None:
            x = self.t2x(self.beep)
            p.setPen(QPen(BEEP_C, 3))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            p.drawText(QPointF(x + 4, 12), _tr("BEEP"))

        # bangs ignored because the gun didn't recoil
        labels = self.rejected_label if isinstance(getattr(self, "rejected_label", None), list) else None
        for k, s in enumerate(self.rejected):
            x = self.t2x(s)
            if -10 <= x <= W + 10:
                p.setPen(QPen(QColor(10, 10, 14, 200), 4))
                p.drawLine(QPointF(x, 34), QPointF(x, wr.bottom()))
                p.setPen(QPen(QColor(235, 238, 245), 2, Qt.DashLine))
                p.drawLine(QPointF(x, 34), QPointF(x, wr.bottom()))
                p.setPen(QColor(235, 238, 245))
                p.drawText(QPointF(x + 4, 46), labels[k] if labels and k < len(labels) else
                           (self.rejected_label if isinstance(getattr(self, "rejected_label", None), str)
                            else _tr("✕ ignored")))

        # shots
        valid = [i for i, s in enumerate(self.shots)
                 if (self.beep is None or s > self.beep) and (self.stop is None or s <= self.stop + 1e-6)]
        num = {i: n + 1 for n, i in enumerate(valid)}
        for i, s in enumerate(self.shots):
            x = self.t2x(s)
            if x < -10 or x > W + 10:
                continue
            c = self.conf[i] if i < len(self.conf) else -1
            col = SHOT_C if (c < 0 or c >= 0.25) else WEAK_C
            if i not in num:
                col = QColor(110, 110, 110)
            if i == self.selected:
                col = SEL_C
            p.setPen(QPen(col, 3 if i == self.selected else 2))
            p.drawLine(QPointF(x, 16), QPointF(x, wr.bottom()))
            if i in num:
                p.drawText(QPointF(x + 3, 30), str(num[i]))

        # playhead
        x = self.t2x(self.playhead)
        p.setPen(QPen(HEAD_C, 1))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    # ---------------------------------------------------------------- mouse
    def _hit(self, x: float):
        best, bd = None, 7.0
        for i, s in enumerate(self.shots):
            d = abs(self.t2x(s) - x)
            if d < bd:
                best, bd = ("shot", i), d
        if self.beep is not None and abs(self.t2x(self.beep) - x) < bd:
            best, bd = ("beep",), abs(self.t2x(self.beep) - x)
        if self.stop is not None and abs(self.t2x(self.stop) - x) < bd:
            best = ("stop",)
        return best

    def mousePressEvent(self, e):
        x = e.position().x()
        if e.button() in (Qt.RightButton, Qt.MiddleButton):
            self._drag = ("pan", x, self.v0, self.v1)
            return
        hit = self._hit(x)
        if hit and hit[0] == "shot":
            self.selected = hit[1]
            self.shotSelected.emit(hit[1])
            self._drag = hit
        elif hit:
            self._drag = hit
        else:
            self._drag = ("seek",)
            self.seekRequested.emit(self.x2t(x))
        self.update()

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if not self._drag:
            self.setCursor(Qt.SizeHorCursor if self._hit(x) else Qt.ArrowCursor)
            return
        t = max(0.0, min(self.duration, self.x2t(x)))
        kind = self._drag[0]
        if kind == "pan":
            _, x0, v0, v1 = self._drag
            dt = (x0 - x) / max(1, self.width()) * (v1 - v0)
            dt = max(-v0, min(self.duration - v1, dt))
            self.v0, self.v1 = v0 + dt, v1 + dt
        elif kind == "seek":
            self.seekRequested.emit(t)
        elif kind == "shot":
            self.shots[self._drag[1]] = t
        elif kind == "beep":
            self.beep = t
        elif kind == "stop":
            self.stop = t
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            kind = self._drag[0]
            if kind == "shot":
                self.shotMoved.emit(self._drag[1], self.shots[self._drag[1]])
            elif kind == "beep" and self.beep is not None:
                self.beepMoved.emit(self.beep)
            elif kind == "stop" and self.stop is not None:
                self.stopMoved.emit(self.stop)
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        x = e.position().x()
        for i, s in enumerate(self.rejected):
            if abs(self.t2x(s) - x) < 7:
                self.restoreRequested.emit(i)
                return
        if not self._hit(x):
            self.addShotRequested.emit(self.x2t(x))

    def wheelEvent(self, e):
        x = e.position().x()
        tc = self.x2t(x)
        f = 0.8 if e.angleDelta().y() > 0 else 1.25
        span = max(0.05, min(self.duration, (self.v1 - self.v0) * f))
        frac = x / max(1, self.width())
        v0 = max(0.0, tc - span * frac)
        self.v0, self.v1 = v0, min(self.duration, v0 + span)
        self.update()
