from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget


class VideoView(QWidget):
    """Shows the preview image; in box mode the user drags a rectangle around the shooter."""
    roiSelected = Signal(float, float, float, float)
    pointClicked = Signal(float, float)
    areaDrawn = Signal(list)          # the shooting area, as normalised (x, y) corners

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 270)
        self.img: QImage | None = None
        self.box_mode = False
        self.box_hint = ""
        self._p0 = None
        self._p1 = None
        self.area_mode = False
        self._pts: list = []
        self.area: list = []          # the stage's fault lines, once drawn, kept on screen
        self.message = "File ▸ New stage… to start"

    def set_image(self, img: QImage):
        self.img = img
        self.update()

    def set_box_mode(self, on: bool, hint: str = "Drag a box around the shooter (Esc to cancel)", click=False):
        self.box_mode = on
        self.box_hint = hint
        self.click_mode = click and on
        self._p0 = self._p1 = None
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.update()

    def set_area_mode(self, on: bool,
                      hint: str = "Click round the shooting area – Enter to close, Esc to cancel"):
        """Trace the fault lines: a shooter is always inside them, so the trace can be too."""
        self.area_mode = on
        self.box_hint = hint
        self._pts = []
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        if on:
            self.setFocus()
        self.update()

    def set_area(self, pts: list):
        self.area = list(pts or [])
        self.update()

    def _to_norm(self, pt) -> tuple:
        ir = self.image_rect()
        return ((pt.x() - ir.left()) / max(1.0, ir.width()),
                (pt.y() - ir.top()) / max(1.0, ir.height()))

    def _from_norm(self, xy) -> QPointF:
        ir = self.image_rect()
        return QPointF(ir.left() + xy[0] * ir.width(), ir.top() + xy[1] * ir.height())

    def _close_area(self):
        pts, self._pts = self._pts, []
        self.area_mode = False
        self.setCursor(Qt.ArrowCursor)
        self.update()
        if len(pts) >= 3:
            self.areaDrawn.emit(pts)

    def image_rect(self) -> QRectF:
        if not self.img:
            return QRectF(self.rect())
        iw, ih = self.img.width(), self.img.height()
        k = min(self.width() / iw, self.height() / ih)
        w, h = iw * k, ih * k
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(8, 9, 12))
        if self.img:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self.image_rect(), self.img)
        else:
            p.setPen(QColor(150, 150, 150))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
        if self.area and not self.area_mode:
            # the stage outline stays visible, so it is obvious the limit is set
            p.setPen(QPen(QColor(90, 210, 255, 150), 2, Qt.DashLine))
            poly = [self._from_norm(q) for q in self.area]
            for a, b in zip(poly, poly[1:] + poly[:1]):
                p.drawLine(a, b)
        if self.area_mode:
            p.setPen(QColor(90, 210, 255))
            p.drawText(QPointF(12, 22), getattr(self, "box_hint", ""))
            if self._pts:
                poly = [self._from_norm(q) for q in self._pts]
                p.setPen(QPen(QColor(90, 210, 255), 2))
                for a, b in zip(poly, poly[1:]):
                    p.drawLine(a, b)
                if len(poly) >= 3:
                    p.setPen(QPen(QColor(90, 210, 255, 110), 2, Qt.DashLine))
                    p.drawLine(poly[-1], poly[0])
                p.setPen(QPen(QColor(255, 255, 255), 1))
                for q in poly:
                    p.drawEllipse(q, 3.5, 3.5)
        if self.box_mode:
            p.setPen(QColor(255, 230, 80))
            p.drawText(QPointF(12, 22), getattr(self, "box_hint", ""))
            if self._p0 and self._p1:
                p.setPen(QPen(QColor(255, 230, 80), 2, Qt.DashLine))
                p.drawRect(QRectF(self._p0, self._p1).normalized())
        p.end()

    def mouseDoubleClickEvent(self, e):
        if self.area_mode:
            self._close_area()
            return
        super().mouseDoubleClickEvent(e)

    def mousePressEvent(self, e):
        if self.area_mode:
            if self.image_rect().contains(e.position()):
                self._pts.append(self._to_norm(e.position()))
                self.update()
            return
        if self.box_mode:
            self._p0 = self._p1 = e.position()
            self.update()

    def mouseMoveEvent(self, e):
        if self.area_mode:
            return
        if self.box_mode and self._p0 is not None:
            self._p1 = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if self.area_mode:
            return
        if not (self.box_mode and self._p0 is not None):
            return
        r = QRectF(self._p0, e.position()).normalized()
        ir = self.image_rect()
        r = r.intersected(ir)
        click = getattr(self, "click_mode", False)
        self.set_box_mode(False)
        if click:
            pt = e.position()
            if ir.contains(pt):
                self.pointClicked.emit((pt.x() - ir.left()) / ir.width(), (pt.y() - ir.top()) / ir.height())
            return
        if r.width() > 4 and r.height() > 4:
            self.roiSelected.emit((r.left() - ir.left()) / ir.width(), (r.top() - ir.top()) / ir.height(),
                                  r.width() / ir.width(), r.height() / ir.height())

    def keyPressEvent(self, e):
        if self.area_mode and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._close_area()
        elif self.area_mode and e.key() == Qt.Key_Escape:
            self._pts = []
            self.set_area_mode(False)
        elif e.key() == Qt.Key_Escape and self.box_mode:
            self.set_box_mode(False)
        else:
            super().keyPressEvent(e)
