"""The loading screen: shows before the heavy parts are loaded, and its sound wave is the progress bar.

Imports nothing but Qt and the light parts of the app, or it would itself be what one waits for. Each step is
something that really has to be loaded, and the wave stands where the loading does. Nothing waits for it.
"""
from __future__ import annotations

import importlib
import math
import random
import re
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QEventLoop, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QLinearGradient, QPainter, QPen, QPixmap,
                           QPolygonF, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget

from .. import __version__, applog
from ..i18n import tr as _tr

W, H = 720, 400
INK, DIM, GREEN, SAND, REST, EDGE = map(QColor, ("#eef1f6", "#8b96a5", "#6FA35A", "#D9B85C", "#5b6c80", "#7fa6bd"))
X0, X1, Y = 206.0, W + 20.0, 306.0              # the wave: runs off the right edge
FONTS = Path(__file__).resolve().parent.parent / "fonts"

# What is loaded, and its share of the time, as measured. Each part is loaded on its own only so that the wave can
# move in between. The main window brings in whatever is left.
STEPS = (("numpy", 7), ("cv2", 5), ("scipy.linalg", 15), ("scipy.spatial", 7), ("scipy.optimize", 8), ("scipy.interpolate", 3),
         ("scipy.stats", 28), ("scipy.signal", 7), ("ipsc.learn", 1), ("ipsc.export", 6), ("ipsc.ui.main_window", 6))
WINDOW = 7                                      # building the main window


def target_svg(svg: str) -> str:
    """The icon's target, without the square behind it and the dark lines round the zones."""
    svg = re.sub(r"<rect[^>]*/>", "", svg)
    return re.sub(r"<(?:g|polygon)\b[^>]*>", lambda m: re.sub(r'\sstroke(?:-[a-z]+)?="[^"]*"', "", m[0]), svg)


def _bars():
    """(where, 0 to 1; half its height; whether it is the beep): a beep and four pairs of shots."""
    r, shots, n, out = random.Random(4), (.22, .27, .41, .46, .62, .67, .82, .87), 156, []
    for i in range(n):
        t = i / (n - 1)
        a, beep = 2 + r.random() * 3, .05 <= t <= .10
        if beep:
            a = 24 + r.random() * 3
        for s in shots:
            if t >= s - .003:
                a = max(a, 50 * math.exp(-(t - s) * 75) * (.8 + .2 * r.random()))
        out.append((t, a * .8, beep))
    return out


def _faint(c: QColor, a: float) -> QColor:
    c = QColor(c)
    c.setAlphaF(a)
    return c


def _line(p, pts, c, w=1.5):
    p.setPen(QPen(c, w, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(*q) for q in pts]))


def _text(p, x, y, s, px, c, weight=QFont.ExtraBold, italic=True, right=False):
    f = QFont("Barlow Condensed")
    f.setPixelSize(px)
    f.setWeight(weight)
    f.setItalic(italic)
    p.setFont(f)
    p.setPen(c)
    p.drawText(QPointF(x - (QFontMetricsF(f).horizontalAdvance(s) if right else 0), y), s)


class LoadingScreen(QWidget):
    def __init__(self, icon_svg: Path):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WA_QuitOnClose, False)     # closing it is not closing the app
        self.setWindowTitle("IPSC Shot Analyzer")
        self.fonts = [QFontDatabase.addApplicationFont(str(FONTS / f"BarlowCondensed-{n}.ttf")) for n in ("ExtraBoldItalic", "SemiBold")]
        self.target = QSvgRenderer(QByteArray(target_svg(Path(icon_svg).read_text(encoding="utf-8")).encode()))
        self.bars, self.done, self.painted, self.still = _bars(), 0.0, False, None
        screen = QGuiApplication.primaryScreen()
        room = screen.availableGeometry() if screen else None
        k = min(1.0, .9 * room.width() / W, .9 * room.height() / H) if room else 1.0
        self.setFixedSize(round(W * k), round(H * k))
        if room:
            self.move(room.center() - self.rect().center())

    # ------------------------------------------------------------------ loading
    def begin(self):
        """Show it, and see to it that it is on the screen before the first heavy step blocks everything."""
        self.show()
        end = time.monotonic() + 0.15                   # a screen that never answers doesn't hold the app up
        while True:
            self._breathe()
            if self.painted or time.monotonic() > end:
                break
            time.sleep(0.002)

    @staticmethod
    def _breathe():
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

    def reached(self, done: float):
        self.done = min(1.0, max(self.done, done))
        if self.isVisible():
            self.repaint()
            self._breathe()

    def load(self):
        """The heavy parts, one after the other."""
        total, so_far = sum(n for _, n in STEPS) + WINDOW, 0
        for name, share in STEPS:
            try:
                importlib.import_module(name)
            except ImportError:
                applog.quiet("a part of the app couldn't be loaded ahead")
                if name.startswith("ipsc"):
                    raise                               # the rest are only brought forward: whoever needs one will say so
            so_far += share
            self.reached(so_far / total)

    def finish(self):
        self.close()
        for n in self.fonts:
            if n >= 0:
                QFontDatabase.removeApplicationFont(n)
        self.fonts = []
        self.deleteLater()

    # ------------------------------------------------------------------ drawing
    def _still(self, dpr: float) -> QPixmap:
        """All that doesn't move, drawn once at the screen's own sharpness."""
        pm = QPixmap(math.ceil(self.width() * dpr), math.ceil(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.scale(self.width() / W, self.height() / H)
        g = QLinearGradient(0, 0, 0, H)
        g.setColorAt(0, QColor("#1a2532"))
        g.setColorAt(1, QColor("#090d13"))
        p.fillRect(QRectF(0, 0, W, H), g)
        # the light panel, whose edge goes round the target
        edge = [(229.7, 0), (286, 72), (286, 188), (184, 317.2), (184, H)]
        g = QLinearGradient(150, 0, W, 0)
        g.setColorAt(0, _faint(QColor("#3d5a6e"), .30))
        g.setColorAt(1, _faint(QColor("#3d5a6e"), 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawPolygon(QPolygonF([QPointF(*q) for q in [*edge, (W, H), (W, 0)]]))
        _line(p, edge, _faint(EDGE, .55), 1.4)
        # the target, out past the top, in a green glow
        cx, cy = 138, 122
        r = QRadialGradient(cx, cy, 230)
        r.setColorAt(0, _faint(GREEN, .30))
        r.setColorAt(1, _faint(GREEN, 0))
        p.fillRect(QRectF(0, 0, W, H), r)
        self.target.render(p, QRectF(cx - 164, cy - 150, 328, 328))
        for k in range(12):
            _line(p, [(286, 78 + k * 9.5), (291 if k % 3 else 295, 78 + k * 9.5)], _faint(INK, .45), 1.2)
        _line(p, [(286, 150), (286, 188), (262, 218.4)], _faint(INK, .8), 3.5)
        _text(p, 346, 124, "IPSC", 116, INK)
        _text(p, 314, 199, "SHOT ANALYZER", 66, GREEN)
        _line(p, [(312, 217), (W - 40, 217), (W - 32, 209)], _faint(SAND, .9), 2)
        for i in range(5):
            _line(p, [(W - 94 + i * 10, 236), (W - 89 + i * 10, 226)], _faint(SAND, .85), 3)
        _line(p, [(W - 74, 16), (W - 28, 16), (W - 16, 28), (W - 16, 66)], _faint(SAND, .9), 2)
        _line(p, [(16, H - 66), (16, H - 28), (28, H - 16), (74, H - 16)], _faint(SAND, .9), 2)
        _line(p, [(X0, Y), (W, Y)], _faint(INK, .10), 1)
        _text(p, 206, H - 20, _tr("Loading…"), 24, DIM, QFont.DemiBold, False)
        _text(p, W - 34, H - 20, __version__, 21, DIM, QFont.DemiBold, False, right=True)
        p.end()
        return pm

    def paintEvent(self, _):
        dpr = self.devicePixelRatioF()
        if self.still is None or self.still.devicePixelRatio() != dpr:
            self.still = self._still(dpr)
        p = QPainter(self)
        p.drawPixmap(0, 0, self.still)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width() / W, self.height() / H)
        # The wave goes on past the edge. The end of the loading is where it can still be seen.
        at = self.done * (W - X0) / (X1 - X0)
        for t, a, beep in self.bars:
            p.fillRect(QRectF(X0 + t * (X1 - X0) - 1.25, Y - a, 2.5, 2 * a), REST if t > at else SAND if beep else GREEN)
        x = X0 + at * (X1 - X0)
        g = QLinearGradient(x - 60, 0, x, 0)
        g.setColorAt(0, _faint(GREEN, 0))
        g.setColorAt(1, _faint(GREEN, .28))
        left = max(X0, x - 60)
        p.fillRect(QRectF(left, Y - 42, x - left, 84), g)
        p.fillRect(QRectF(x - 1, Y - 48, 2, 96), INK)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawPolygon(QPolygonF([QPointF(x - 6, Y - 54), QPointF(x + 6, Y - 54), QPointF(x, Y - 46)]))
        p.end()
        self.painted = True
