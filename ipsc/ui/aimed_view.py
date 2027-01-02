"""The picture at a shot with the target it was aimed at, and a click to put it right."""
from __future__ import annotations

import threading

import cv2
from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import aimed, applog, steel
from ..i18n import tr as _tr
from ..media import grab_strip, probe

MARK, CROSS, DIM = "#d77bd0", "#78ff78", "#9aa1ad"


class _Loader(QObject):
    ready = Signal(int, object)

    def get(self, n, path, t):
        def job():
            try:
                fps = float(probe(path).fps or 30.0)
                fr = grab_strip(path, max(0.0, t), fps, 0, 0, (0.0, 0.0, 1.0, 1.0), aimed.WIDE)
                self.ready.emit(n, fr[0][1] if fr else None)
            except Exception:  # noqa: BLE001                 # the window may be gone, or the file
                applog.quiet("the picture of a target couldn't be read")
        threading.Thread(target=job, daemon=True).start()


class TargetPicture(QLabel):
    """Round the target when close is set, or the whole picture."""

    clicked = Signal(float, float)

    def __init__(self, wide=420, close=True, parent=None):
        super().__init__(parent)
        self.wide, self.close_up = wide, close
        self.turn, self.img, self.q, self.off, self.shown = 0, None, None, (), None
        self.cut = (0.0, 0.0, 1.0)                      # left, top and width, in picture widths
        self.setFixedSize(wide, wide * 9 // 16)
        self.setAlignment(Qt.AlignCenter)
        self.loader = _Loader()
        self.loader.ready.connect(self._ready)

    def show_shot(self, track, i, seen):
        """seen: aimed.of(track). Loads the picture only when it is another one."""
        self.q, self.off = seen.get(i), tuple(track.aim_off)
        r = self.q.row if self.q else None
        at = (r.get("p") or r["t"]) if r else None
        if at is None:
            self.turn += 1
            self.img = self.shown = None
            self.clear()
        elif (track.video_path, at) != self.shown:
            self.turn += 1
            self.shown, self.img = (track.video_path, at), None
            self.clear()
            self.loader.get(self.turn, track.video_path, at)
        else:
            self._draw()
        self.setCursor(Qt.PointingHandCursor if r else Qt.ArrowCursor)

    def _ready(self, n, img):
        if n == self.turn and img is not None:
            self.img = img
            self._draw()

    def _draw(self):
        if self.img is None or self.q is None:
            return
        H, W = self.img.shape[:2]
        r, high = self.q.row, H / W
        if self.close_up and r["g"] and self.off:
            c = r["c"][r["pick"]] if r["pick"] >= 0 else None
            w = 0.42 if c is None or c[3] > 0.02 else 0.22              # small steel: nearer
            x = min(max(0.0, r["g"][0] + self.off[0] - w / 2), 1 - w)
            y = min(max(0.0, r["g"][1] + self.off[1] - w * (0.25 if w > 0.3 else 0.28)), max(0.0, high - w * 9 / 16))
        else:
            x, y, w = 0.0, 0.0, 1.0
        self.cut = (x, y, w)
        k = self.devicePixelRatioF()
        part = self.img[int(y * W):int((y + w * 9 / 16) * W), int(x * W):int((x + w) * W)]
        rgb = cv2.cvtColor(part, cv2.COLOR_BGR2RGB)
        pm = QPixmap.fromImage(QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy())
        pm = pm.scaledToWidth(round(self.wide * k), Qt.SmoothTransformation)
        pm.setDevicePixelRatio(k)
        z = self.wide / w
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        if r["pick"] >= 0:
            c = r["c"][r["pick"]]
            q = steel.lay(self.q.kind if self.q.kind in steel.TALL else r.get("kind") or "paper", c[2] * z + 2, c[3] * z + 2, r.get("lean", 0.0)) + [(c[0] - x) * z, (c[1] - y) * z]
            shape = QPolygonF([QPointF(*v) for v in q])
            for col, wide in (("#12110e", 4.5), (MARK, 2.4)):
                p.setPen(QPen(QColor(col), wide, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPolygon(shape)
        if r["g"] and self.off:
            cx, cy = (r["g"][0] + self.off[0] - x) * z, (r["g"][1] + self.off[1] - y) * z
            for col, wide in (("#12110e", 4), (CROSS, 2)):
                p.setPen(QPen(QColor(col), wide))
                p.drawLine(QPointF(cx - 8, cy), QPointF(cx + 8, cy))
                p.drawLine(QPointF(cx, cy - 8), QPointF(cx, cy + 8))
        p.end()
        self.setPixmap(pm)

    def mousePressEvent(self, e):
        if self.img is not None and self.q is not None and e.button() == Qt.LeftButton:
            x, y, w = self.cut
            self.clicked.emit(x + e.position().x() / self.wide * w, y + e.position().y() / self.wide * w)


def words(track, i, q) -> str:
    """What is known of one shot, in a sentence or two."""
    if q is None:
        return _tr("This shot hasn't been measured yet.")
    if q.why in ("gun", "none", "said"):
        return _tr(aimed.WHY[q.why]) + "."
    size = _tr("The target is {0:.1f} % of the picture's width.", 100 * q.size)
    if q.fell:
        size += " " + _tr("It went down after the shot.")
    if q.held is None:
        return _tr("The time the aim was on the target couldn't be measured.") + " " + _tr(aimed.WHY[q.why]) + ". " + size
    if q.whole:
        return (_tr("The aim was on the target ever since the beep, or longer back than was looked.") if i == 0 else
                _tr("The aim stayed on the target since the shot before.")) + " " + size
    return _tr("The aim was on the target for <b>{0:.2f} s</b> before the shot.", q.held) + " " + size


class AimedView(QWidget):
    """The picture, the words and the buttons, for the Review tab."""

    corrected = Signal(object)                          # (x, y), or None for no target
    measure = Signal()
    forget = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 4, 0, 4)
        self.pic = TargetPicture()
        self.pic.clicked.connect(lambda x, y: self.corrected.emit((x, y)))
        h.addWidget(self.pic)
        v = QVBoxLayout()
        self.text, self.hint, self.known = QLabel(), QLabel(), QLabel()
        for q in (self.text, self.hint, self.known):
            q.setWordWrap(True)
        self.hint.setStyleSheet(f"color:{DIM}")
        self.known.setStyleSheet(f"color:{DIM}")
        self.hint.setText(_tr("Outline: the target. Cross: about where the gun points. If the wrong target is outlined, say above what it was and click the right one."))
        v.addWidget(QLabel(_tr("<b>Aimed at</b>")))
        v.addWidget(self.text)
        v.addWidget(self.hint)
        row = QHBoxLayout()
        self.b_none = QPushButton(_tr("No target here"))
        self.b_measure = QPushButton()
        self.b_forget = QPushButton(_tr("Forget"))
        self.b_forget.setToolTip(_tr("Forget what the corrections have taught, in this run and all others. The corrections themselves stay."))
        for b, s in ((self.b_none, lambda: self.corrected.emit(None)), (self.b_measure, self.measure.emit)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, s=s: s())
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(self.known, 1)
        self.b_forget.setAutoDefault(False)
        self.b_forget.clicked.connect(lambda: self.forget.emit())
        row.addWidget(self.b_forget)
        v.addLayout(row)
        v.addStretch(1)
        h.addLayout(v, 1)

    def load(self, track, i, seen, can):
        """can: whether this run can be measured at all. Without that, and with nothing measured, it isn't shown."""
        self.setVisible(bool(seen) or can)
        if not seen and not can:
            return
        q = seen.get(i)
        self.pic.setVisible(q is not None)
        self.pic.show_shot(track, i, seen)
        self.text.setText(words(track, i, q) if seen else
                          _tr("See which target each shot was aimed at, and how long the aim was on it. Click on the gun once, and the "
                              "app does the rest."))
        self.hint.setVisible(q is not None and q.why != "gun")
        self.b_none.setVisible(q is not None and q.why not in ("gun", "said"))
        self.b_measure.setVisible(can)
        self.b_measure.setText(_tr("Measure again…") if seen else _tr("Measure aim and transitions…"))
        n = aimed.taste().n + sum(map(len, aimed.taste().looks.values()))
        self.known.setVisible(bool(seen) and n > 0)
        self.b_forget.setVisible(bool(seen) and n > 0)
        self.known.setText(_tr("The app has learned from {0} {0|example|examples} in your corrections.", n))
