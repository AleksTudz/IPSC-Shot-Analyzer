"""Playback speed control: a slider from 5 % to 200 % (log scale, so the slow end is fine-grained),
the value as text, and steps for the [ / ] keys. Double-click the value to go back to 100 %."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget

from ..i18n import tr as _tr

LO, HI = 0.05, 2.0
STEPS = (0.05, 0.075, 0.1, 0.15, 0.2, 0.25, 0.33, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)   # [ / ] keys
TICKS = 1000


class _Label(QLabel):
    doubleClicked = Signal()

    def mouseDoubleClickEvent(self, _):
        self.doubleClicked.emit()


class SpeedControl(QWidget):
    speedChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, TICKS)
        self.slider.setFixedWidth(120)
        self.slider.setPageStep(TICKS // 20)
        self.label = _Label()
        self.label.setMinimumWidth(48)
        self.label.setToolTip(_tr("Double-click: back to normal speed"))
        lay.addWidget(QLabel(_tr("Speed")))
        lay.addWidget(self.slider)
        lay.addWidget(self.label)
        tip = (_tr("Playback speed, 5 % – 200 %. Slow motion keeps the sound (slower and deeper), so shots close\n"
               "together are easy to hear apart. Keys: − slower, + faster, 0 normal (also [ ] \\).\n"
               "Double-click the value for 100 %."))
        self.setToolTip(tip)
        self.slider.setToolTip(tip)
        self._speed = 1.0
        self.slider.valueChanged.connect(self._moved)
        self.label.doubleClicked.connect(lambda: self.set_speed(1.0))
        self.set_speed(1.0)

    @staticmethod
    def _to_tick(v: float) -> int:
        return round(math.log(v / LO) / math.log(HI / LO) * TICKS)

    @staticmethod
    def _from_tick(k: int) -> float:
        v = LO * (HI / LO) ** (k / TICKS)
        # snap to the round values so 100 % really is 1.0 (sample-exact sound)
        for s in STEPS:
            if abs(v - s) / s < 0.012:
                return s
        return round(v, 3)

    def speed(self) -> float:
        return self._speed

    def set_speed(self, v: float):
        v = min(HI, max(LO, float(v)))
        self.slider.blockSignals(True)
        self.slider.setValue(self._to_tick(v))
        self.slider.blockSignals(False)
        self._apply(v)

    def step(self, d: int):
        """d = -1 slower, +1 faster, through STEPS."""
        if d > 0:
            nxt = [s for s in STEPS if s > self._speed + 1e-6]
            self.set_speed(nxt[0] if nxt else HI)
        else:
            prv = [s for s in STEPS if s < self._speed - 1e-6]
            self.set_speed(prv[-1] if prv else LO)

    def _moved(self, k):
        self._apply(self._from_tick(k))

    def _apply(self, v):
        changed = abs(v - self._speed) > 1e-9
        self._speed = v
        pct = v * 100
        self.label.setText(f"{pct:.0f} %" if pct >= 10 else f"{pct:.1f} %")
        self.label.setStyleSheet("" if v == 1.0 else "color:#c9a96e; font-weight:bold")
        if changed:
            self.speedChanged.emit(v)
