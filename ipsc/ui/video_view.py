from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..i18n import tr as _tr


class VideoView(QWidget):
    """Shows the preview image; in box mode the user drags a rectangle around the shooter."""
    roiSelected = Signal(float, float, float, float)
    pointClicked = Signal(float, float)
    personPicked = Signal(tuple)      # the box, normalised (x, y, w, h), that was clicked
    pickCancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 270)
        self.img: QImage | None = None
        self.box_mode = False
        self.box_hint = ""
        self._p0 = None
        self._p1 = None
        self.pick_mode = False
        self.people: list = []        # boxes to choose between, normalised (x, y, w, h)
        self._hot = -1
        self.setMouseTracking(True)
        self.message = _tr("File ▸ New stage… to start")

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

    def set_pick_mode(self, on: bool, people=(), hint: str = ""):
        """Show a box round everybody, and let the user click the one that is the shooter."""
        self.pick_mode = on
        self.people = [tuple(b) for b in people] if on else []
        self.box_hint = hint
        self._hot = -1
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def _box(self, b) -> QRectF:
        return QRectF(self._from_norm((b[0], b[1])), self._from_norm((b[0] + b[2], b[1] + b[3])))

    def _under(self, pt) -> int:
        """The box under the pointer: the smallest, where they overlap. A little room is given."""
        k = [(r.width() * r.height(), n) for n, r in enumerate(map(self._box, self.people))
             if r.adjusted(-5, -5, 5, 5).contains(pt)]
        return min(k)[1] if k else -1

    def _from_norm(self, xy) -> QPointF:
        ir = self.image_rect()
        return QPointF(ir.left() + xy[0] * ir.width(), ir.top() + xy[1] * ir.height())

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
        if self.pick_mode:
            p.setRenderHint(QPainter.Antialiasing)
            for n, b in enumerate(self.people):
                r, hot = self._box(b), n == self._hot
                p.setPen(QPen(QColor(0, 0, 0, 200), 6 if hot else 4))
                p.setBrush(QColor(255, 230, 80, 60) if hot else Qt.NoBrush)
                p.drawRect(r)
                p.setPen(QPen(QColor(255, 230, 80), 4 if hot else 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r)
            m = p.fontMetrics()
            bar = QRectF(8, 8, m.horizontalAdvance(self.box_hint) + 20, m.height() + 10)
            p.fillRect(bar, QColor(0, 0, 0, 190))
            p.setPen(QColor(255, 230, 80))
            p.drawText(bar, Qt.AlignCenter, self.box_hint)
        if self.box_mode:
            p.setPen(QColor(255, 230, 80))
            p.drawText(QPointF(12, 22), getattr(self, "box_hint", ""))
            if self._p0 and self._p1:
                p.setPen(QPen(QColor(255, 230, 80), 2, Qt.DashLine))
                p.drawRect(QRectF(self._p0, self._p1).normalized())
        p.end()

    def mousePressEvent(self, e):
        if self.pick_mode:
            k = self._under(e.position())
            if k >= 0 and e.button() == Qt.LeftButton:
                box = self.people[k]
                self.set_pick_mode(False)
                self.personPicked.emit(box)
            return
        if self.box_mode:
            self._p0 = self._p1 = e.position()
            self.update()

    def mouseMoveEvent(self, e):
        if self.pick_mode:
            k = self._under(e.position())
            if k != self._hot:
                self._hot = k
                self.setCursor(Qt.PointingHandCursor if k >= 0 else Qt.ArrowCursor)
                self.update()
            return
        if self.box_mode and self._p0 is not None:
            self._p1 = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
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
        if self.pick_mode and e.key() == Qt.Key_Escape:
            self.set_pick_mode(False)
            self.pickCancelled.emit()
        elif e.key() == Qt.Key_Escape and self.box_mode:
            self.set_box_mode(False)
        else:
            super().keyPressEvent(e)
