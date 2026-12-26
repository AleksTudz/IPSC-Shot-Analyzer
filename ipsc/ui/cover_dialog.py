"""Deciding how a cover picture meets a frame it is not the shape of.

A photograph is rarely the shape of the film it is about to open. Something has to give: either
the sides are cut off, or the picture sits inside the frame with empty space around it, or it
is pushed and pulled until it fits. Which of those is right depends on what is in the picture -
a wide team photo survives being cropped to 16:9 and loses half its people at 9:16 - so the app
asks rather than choosing, and shows the answer in every shape the match can be exported as,
because a choice that looks right in one is often wrong in the other.
"""
from __future__ import annotations

import os
from typing import List, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QSlider, QVBoxLayout, QWidget)

from ..i18n import tr as _tr
from ..intro_card import IMAGE_FITS, place

# Every shape a match can come out as, so the choice is made against all of them at once.
FORMATS: List[Tuple[str, int, int]] = [("Landscape 16:9", 16, 9), ("Vertical 9:16", 9, 16)]


class Pane(QWidget):
    """One format, drawn as it will actually come out."""

    def __init__(self, label: str, ar_w: int, ar_h: int, parent=None):
        super().__init__(parent)
        self.label, self.ar = label, ar_w / ar_h
        self.src: QImage | None = None
        self.fit, self.scale, self.ax, self.ay = "cover", 1.0, 0.5, 0.5
        self.setMinimumSize(190, 230)

    def set_image(self, src: QImage | None):
        self.src = src
        self.update()

    def set_fit(self, fit, scale, ax, ay):
        self.fit, self.scale, self.ax, self.ay = fit, scale, ax, ay
        self.update()

    def _frame(self) -> QRectF:
        pad, top = 8.0, 22.0
        w, h = self.width() - 2 * pad, self.height() - top - pad
        fw = min(w, h * self.ar)
        fh = fw / self.ar
        return QRectF(pad + (w - fw) / 2, top + (h - fh) / 2, fw, fh)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        f = self._frame()
        p.setPen(QColor(150, 150, 150))
        p.setFont(QFont(self.font().family(), 8))
        p.drawText(QRectF(0, 2, self.width(), 16), Qt.AlignHCenter, self.label)
        p.fillRect(f, QColor(18, 18, 20))
        if self.src is not None and not self.src.isNull():
            x, y, iw, ih = place(self.src.width(), self.src.height(),
                                 int(f.width()), int(f.height()), self.fit, self.scale, self.ax, self.ay)
            p.save()
            p.setClipRect(f)
            sc = self.src.scaled(max(2, int(iw)), max(2, int(ih)),
                                 Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p.drawImage(QPointF(f.left() + x, f.top() + y), sc)
            p.restore()
        # the frame edge, and thirds to judge the crop against
        p.setPen(QPen(QColor(230, 190, 90), 1.4))
        p.drawRect(f)
        p.setPen(QPen(QColor(255, 255, 255, 48), 1, Qt.DashLine))
        for i in (1, 2):
            p.drawLine(QPointF(f.left() + f.width() * i / 3, f.top()),
                       QPointF(f.left() + f.width() * i / 3, f.bottom()))
            p.drawLine(QPointF(f.left(), f.top() + f.height() * i / 3),
                       QPointF(f.right(), f.top() + f.height() * i / 3))
        p.end()


class CoverFitDialog(QDialog):
    """Ask how the cover should meet the frame, and show the answer in every format."""

    changed = Signal()

    def __init__(self, path: str, fit="cover", scale=1.0, ax=0.5, ay=0.5, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Fit the cover image"))
        self.src = QImage(path) if path and os.path.exists(path) else None
        self.panes = [Pane(lbl, w, h) for lbl, w, h in FORMATS]

        why = QLabel(_tr("This picture is not the shape of the film. Choose what happens to it — "
                     "each format is shown as it will come out."))
        why.setWordWrap(True)

        self.fit = QComboBox()
        for key, lbl in IMAGE_FITS:
            self.fit.addItem(lbl, key)
        self.fit.setCurrentIndex(max(0, self.fit.findData(fit)))
        self.zoom = self._slider(20, 300, int(scale * 100))
        self.px = self._slider(0, 100, int(ax * 100))
        self.py = self._slider(0, 100, int(ay * 100))

        form = QFormLayout()
        form.addRow(_tr("Fit"), self.fit)
        form.addRow(_tr("Zoom"), self.zoom)
        form.addRow(_tr("Left ↔ right"), self.px)
        form.addRow(_tr("Top ↕ bottom"), self.py)

        row = QHBoxLayout()
        for pane in self.panes:
            row.addWidget(pane, 1)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(why)
        lay.addLayout(row, 1)
        lay.addLayout(form)
        lay.addWidget(bb)

        for w in (self.zoom, self.px, self.py):
            w.valueChanged.connect(self._refresh)
        self.fit.currentIndexChanged.connect(self._refresh)
        for pane in self.panes:
            pane.set_image(self.src)
        self._refresh()
        self.resize(520, 440)

    @staticmethod
    def _slider(lo, hi, v):
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setValue(max(lo, min(hi, v)))
        return s

    def values(self):
        return (self.fit.currentData(), self.zoom.value() / 100.0,
                self.px.value() / 100.0, self.py.value() / 100.0)

    def _refresh(self):
        fit, scale, ax, ay = self.values()
        # nothing to position when the whole picture is inside the frame
        movable = fit in ("cover", "manual")
        self.px.setEnabled(movable)
        self.py.setEnabled(movable)
        for pane in self.panes:
            pane.set_fit(fit, scale, ax, ay)
        self.changed.emit()


def misfits(path: str, out_w: int, out_h: int, tol: float = 0.02) -> bool:
    """Is this picture a different shape from the frame, by enough to be worth asking about?"""
    if not path or not os.path.exists(path) or out_w <= 0 or out_h <= 0:
        return False
    img = QImage(path)
    if img.isNull() or img.height() <= 0:
        return False
    a, b = img.width() / img.height(), out_w / out_h
    return abs(a - b) / max(a, b) > tol
