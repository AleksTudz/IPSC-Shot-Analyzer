"""The pictures for posts and for the GitHub page, drawn with the loading screen's own artwork.

    python tools/marketing.py <folder>      -> instagram.png (1080 x 1350) and banner.png (1280 x 640)
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt                                                  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,    # noqa: E402
                           QPolygonF, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer                                                                      # noqa: E402
from PySide6.QtWidgets import QApplication                                                                  # noqa: E402
from ipsc.ui.loading import EDGE, FONTS, GREEN, INK, REST, SAND, _bars, _faint, _line, _text, target_svg   # noqa: E402


def width(s, px, weight=QFont.ExtraBold, italic=True):
    f = QFont("Barlow Condensed")
    f.setPixelSize(px)
    f.setWeight(weight)
    f.setItalic(italic)
    return QFontMetricsF(f).horizontalAdvance(s)


def ground(p, W, H, edge, cx, cy, size, glow):
    g = QLinearGradient(0, 0, 0, H)
    g.setColorAt(0, QColor("#1a2532"))
    g.setColorAt(1, QColor("#090d13"))
    p.fillRect(QRectF(0, 0, W, H), g)
    g = QLinearGradient(min(x for x, _ in edge), 0, W, 0)
    g.setColorAt(0, _faint(QColor("#3d5a6e"), .34))
    g.setColorAt(1, _faint(QColor("#3d5a6e"), .02))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPolygon(QPolygonF([QPointF(*q) for q in [*edge, (W, H), (W, 0)]]))
    r = QRadialGradient(cx, cy, glow)
    r.setColorAt(0, _faint(GREEN, .32))
    r.setColorAt(1, _faint(GREEN, 0))
    p.fillRect(QRectF(0, 0, W, H), r)
    TARGET.render(p, QRectF(cx - size / 2, cy - size * .457, size, size))


def corners(p, W, H, m, n, w):
    c = n * .22
    _line(p, [(W - m - n, m), (W - m - c, m), (W - m, m + c), (W - m, m + n)], _faint(SAND, .9), w)
    _line(p, [(m, H - m - n), (m, H - m - c), (m + c, H - m), (m + n, H - m)], _faint(SAND, .9), w)


def wave(p, x0, x1, y, k, at, w):
    """The loading screen's wave, k times as high, and how far it has come."""
    _line(p, [(x0, y), (x1, y)], _faint(INK, .10), 2)
    for t, a, beep in _bars():
        p.fillRect(QRectF(x0 + t * (x1 - x0) - w / 2, y - a * k, w, 2 * a * k), REST if t > at else SAND if beep else GREEN)
    x, h = x0 + at * (x1 - x0), 48 * k
    g = QLinearGradient(x - 60 * k, 0, x, 0)
    g.setColorAt(0, _faint(GREEN, 0))
    g.setColorAt(1, _faint(GREEN, .28))
    p.fillRect(QRectF(x - 60 * k, y - h * .88, 60 * k, h * 1.76), g)
    p.fillRect(QRectF(x - k, y - h, 2 * k, 2 * h), INK)
    p.setPen(Qt.NoPen)
    p.setBrush(INK)
    p.drawPolygon(QPolygonF([QPointF(x - 6 * k, y - h - 6 * k), QPointF(x + 6 * k, y - h - 6 * k), QPointF(x, y - h + 2 * k)]))


def ticks(p, x, y, k):
    for i in range(5):
        _line(p, [(x + i * 10 * k, y), (x + (5 + i * 10) * k, y - 10 * k)], _faint(SAND, .85), 3 * k)


def instagram(p, W=1080, H=1350):
    edge = [(600, 0), (742, 182), (742, 486), (476, 826), (476, 870)]
    ground(p, W, H, [*edge[:4], (60, 1357)], 372, 322, 830, 620)
    _line(p, [*edge[:3], (676, 570)], _faint(EDGE, .55), 3)
    for k in range(12):
        _line(p, [(742, 206 + k * 24), (754 if k % 3 else 764, 206 + k * 24)], _faint(INK, .45), 3)
    _line(p, [(742, 390), (742, 486), (682, 562)], _faint(INK, .8), 8)
    _text(p, W - 64, 812, "IPSC", 290, INK, right=True)
    _text(p, W - 64, 966, "SHOT ANALYZER", 161, GREEN, right=True)
    x = W - 64 - width("SHOT ANALYZER", 161)
    _line(p, [(x - 6, 1002), (W - 84, 1002), (W - 64, 982)], _faint(SAND, .9), 4)
    _text(p, x - 2, 1068, "See where your time goes", 56, INK, QFont.DemiBold, False)
    ticks(p, W - 64 - 112, 1062, 2.3)
    wave(p, 64, W + 30, 1176, 1.25, .70, 4.4)
    _text(p, 64, 1292, "Free beta for Windows, macOS and Linux", 36, INK, QFont.DemiBold, False)
    corners(p, W, H, 26, 110, 4)


def banner(p, W=1280, H=640):
    edge = [(392, 0), (486, 120), (486, 322), (318, 536), (318, H)]
    ground(p, W, H, edge, 236, 212, 556, 420)
    _line(p, edge, _faint(EDGE, .55), 2.2)
    for k in range(12):
        _line(p, [(486, 134 + k * 16), (494 if k % 3 else 501, 134 + k * 16)], _faint(INK, .45), 2)
    _line(p, [(486, 256), (486, 322), (446, 373)], _faint(INK, .8), 5.5)
    _text(p, 586, 206, "IPSC", 186, INK)
    _text(p, 538, 324, "SHOT ANALYZER", 117, GREEN)
    r = 536 + width("SHOT ANALYZER", 117)
    _line(p, [(534, 358), (r - 14, 358), (r, 344)], _faint(SAND, .9), 3)
    _text(p, 536, 406, "See where your time goes", 40, INK, QFont.DemiBold, False)
    ticks(p, r - 82, 402, 1.6)
    wave(p, 356, W + 34, 496, 1.0, .70, 3.2)
    _text(p, 356, 594, "Free beta for Windows, macOS and Linux", 29, INK, QFont.DemiBold, False)
    corners(p, W, H, 20, 74, 3)


if __name__ == "__main__":
    app = QApplication([])
    for n in ("ExtraBoldItalic", "SemiBold"):
        QFontDatabase.addApplicationFont(str(FONTS / f"BarlowCondensed-{n}.ttf"))
    icon = next(ROOT.rglob("icon.svg"))
    TARGET = QSvgRenderer(QByteArray(target_svg(icon.read_text(encoding="utf-8")).encode()))
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, draw, size in (("instagram", instagram, (1080, 1350)), ("banner", banner, (1280, 640))):
        im = QImage(*size, QImage.Format_RGB32)
        p = QPainter(im)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        draw(p)
        p.end()
        im.save(str(out / f"{name}.png"))
