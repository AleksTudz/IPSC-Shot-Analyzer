"""Start-of-clip animations.

Two families:

* **marker intros** – drawn over the tracked shooter in top-down and side-by-side, in the style of a
  targeting system coming online;
* **HUD intros** – how the elements along the top of a HUD clip arrive, and how each new split joins
  the list.

Everything is a pure function of a 0..1 progress, so a frame rendered on its own always looks the
same – which matters, because export renders every frame independently.
"""
from __future__ import annotations

import math
import random
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF, QTransform

from .i18n import tr as _tr

MARKER_EFFECTS = [
    ("none", _tr("None")),
    ("lock", _tr("Target lock – brackets snap in")),
    ("crosshair", _tr("Crosshair – spins down onto the shooter")),
    ("scan", _tr("Scan line – sweeps down and reveals the box")),
    ("radar", _tr("Radar sweep – ring, sweep and blip")),
    ("reticle", _tr("Reticle boot – segments assemble")),
    ("dossier", _tr("Dossier – bars close in, name unrolls")),
]
MARKER_KEYS = [k for k, _ in MARKER_EFFECTS]

HUD_EFFECTS = [
    ("none", _tr("None")),
    ("slide", _tr("Slide in from the edges")),
    ("typewriter", _tr("Type on, with a cursor")),
    ("glitch", _tr("Glitch – scramble and settle")),
    ("wipe", _tr("Light wipe across")),
    ("build", _tr("Build – frames draw, then the text")),
    ("dropin", _tr("Drop in from above")),
]
HUD_KEYS = [k for k, _ in HUD_EFFECTS]


def ease_out(x: float) -> float:
    return 1 - (1 - x) ** 3


def ease_back(x: float, k: float = 1.9) -> float:
    return 1 + (k + 1) * (x - 1) ** 3 + k * (x - 1) ** 2


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def stagger(prog: float, i: int, n: int, overlap: float = 0.55) -> float:
    """Progress for item i when n items arrive one after another, overlapping a little."""
    if n <= 1:
        return _clamp(prog)
    step = (1.0 - overlap) / max(1, n - 1)
    return _clamp((prog - i * step) / max(1e-6, overlap))


# =============================================================================================
# marker intros – drawn over the shooter
# =============================================================================================
def _brackets(p, cx, cy, half, s, color, pull, alpha=255, arm=0.34):
    """Four corner brackets, `pull` fractions of the box away from where they belong."""
    d = half * (1 + pull)
    a = half * arm
    p.setBrush(Qt.NoBrush)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = cx + sx * d, cy + sy * d
            path = QPainterPath(QPointF(x - sx * a, y))
            path.lineTo(QPointF(x, y))
            path.lineTo(QPointF(x, y - sy * a))
            p.setPen(QPen(QColor(0, 0, 0, min(160, alpha)), 5.5 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawPath(path)
            c = QColor(color)
            c.setAlpha(alpha)
            p.setPen(QPen(c, 3.0 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawPath(path)


def _tag(p, sty, x, y, h, text, color, s, alpha=1.0, px=22):
    if not text or alpha <= 0.01:
        return
    p.save()
    p.setOpacity(p.opacity() * alpha)
    sty.tag(p, x, y, h, text, color, sty.col("ink"), px * s)
    p.restore()


def _label_w(sty, text, s, px=22, h=30):
    from .overlay import text_w
    return text_w(sty.font(px * s, "xb"), text) + h * s * 0.9


def draw_marker_intro(p: QPainter, sty, region: QRectF, cx: float, cy: float, body: float,
                      color: QColor, name: str, sub: str, effect: str, prog: float):
    """One frame of the shooter intro. `body` is roughly how tall the shooter is on screen."""
    if effect == "none" or not (0.0 <= prog <= 1.0):
        return
    s = max(0.35, region.height() / 1080.0)
    half = max(26 * s, body * 0.62)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    fade_out = _clamp((prog - 0.88) / 0.12)
    p.setOpacity(1.0 - 0.0 * fade_out)
    ink = sty.col("ink")

    if effect == "lock":
        k = ease_out(_clamp(prog / 0.55))
        pull = (1 - k) * 1.9
        _brackets(p, cx, cy, half, s, color, pull, alpha=int(255 * _clamp(prog / 0.25)))
        if prog > 0.5:                                    # cross ticks snap in
            t = ease_out(_clamp((prog - 0.5) / 0.3))
            p.setPen(QPen(QColor(255, 255, 255, int(200 * t)), 1.6 * s))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                p.drawLine(QPointF(cx + dx * half * 0.30, cy + dy * half * 0.30),
                           QPointF(cx + dx * half * (0.30 + 0.26 * t), cy + dy * half * (0.30 + 0.26 * t)))
        if prog > 0.62:
            a = _clamp((prog - 0.62) / 0.2)
            if int(prog * 22) % 2 or prog > 0.8:          # a couple of flashes, then steady
                _tag(p, sty, cx - _label_w(sty, name, s) / 2, cy + half + 8 * s, 30 * s, name, color, s, a)
                if sub:
                    from .overlay import draw_text
                    f = sty.font(13 * s, "b")
                    draw_text(p, cx, cy + half + 42 * s, sub, f, QColor(235, 240, 248, int(220 * a)),
                              Qt.AlignHCenter)

    elif effect == "crosshair":
        k = ease_out(_clamp(prog / 0.65))
        scale = 3.4 - 2.4 * k
        rot = -200 * (1 - k)
        r = half * scale
        p.save()
        p.translate(cx, cy)
        p.rotate(rot)
        a = int(255 * _clamp(prog / 0.2))
        p.setPen(QPen(QColor(0, 0, 0, min(140, a)), 5 * s))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), r, r)
        c = QColor(color)
        c.setAlpha(a)
        p.setPen(QPen(c, 2.4 * s))
        p.drawEllipse(QPointF(0, 0), r, r)
        for ang in range(0, 360, 90):
            rad = math.radians(ang)
            p.drawLine(QPointF(math.cos(rad) * r * 0.55, math.sin(rad) * r * 0.55),
                       QPointF(math.cos(rad) * r * 1.22, math.sin(rad) * r * 1.22))
        p.setPen(QPen(QColor(255, 255, 255, a), 1.4 * s))
        p.drawEllipse(QPointF(0, 0), r * 0.16, r * 0.16)
        p.restore()
        if prog > 0.6:
            t = ease_out(_clamp((prog - 0.6) / 0.3))
            w = _label_w(sty, name, s)
            _tag(p, sty, cx + half * 0.7, cy - 15 * s, 30 * s, name, color, s, t)
            if sub:
                from .overlay import draw_text
                draw_text(p, cx + half * 0.7, cy + 20 * s, sub, sty.font(13 * s, "b"),
                          QColor(235, 240, 248, int(220 * t)), Qt.AlignLeft)

    elif effect == "scan":
        from PySide6.QtGui import QLinearGradient
        y = region.top() + prog * region.height()
        trail = max(18.0, region.height() * 0.07)
        g = QLinearGradient(0, y - trail, 0, y)          # glow trailing behind the line
        c0, c1 = QColor(color), QColor(color)
        c0.setAlpha(0)
        c1.setAlpha(110)
        g.setColorAt(0.0, c0)
        g.setColorAt(1.0, c1)
        p.setPen(Qt.NoPen)
        p.fillRect(QRectF(region.left(), y - trail, region.width(), trail), g)
        p.setPen(QPen(QColor(255, 255, 255, 235), max(1.6, 2.4 * s)))
        p.drawLine(QPointF(region.left(), y), QPointF(region.right(), y))
        p.setPen(QPen(QColor(255, 255, 255, 90), max(1.0, 1.2 * s)))
        p.drawLine(QPointF(region.left(), y + 2.5 * s), QPointF(region.right(), y + 2.5 * s))
        if y > cy - half:                                  # the box is revealed as the line passes
            rv = _clamp((y - (cy - half)) / max(1.0, 2 * half))
            p.save()
            p.setClipRect(QRectF(cx - half * 1.6, cy - half, half * 3.2, 2 * half * rv))
            _brackets(p, cx, cy, half, s, color, 0.0, alpha=230)
            p.setPen(QPen(QColor(255, 255, 255, 70), 1.0 * s))
            for i in range(1, 4):
                yy = cy - half + 2 * half * i / 4
                p.drawLine(QPointF(cx - half, yy), QPointF(cx + half, yy))
            p.restore()
        if prog > 0.72:
            _tag(p, sty, cx - _label_w(sty, name, s) / 2, cy + half + 8 * s, 30 * s, name, color, s,
                 _clamp((prog - 0.72) / 0.22))

    elif effect == "radar":
        r = half * 1.35
        a = int(210 * _clamp(prog / 0.15))
        c = QColor(color)
        c.setAlpha(a)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, min(120, a)), 4 * s))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(c, 2 * s))
        for f in (1.0, 0.62, 0.3):
            p.drawEllipse(QPointF(cx, cy), r * f, r * f)
        sweep = _clamp(prog / 0.75)
        ang = 360 * sweep
        path = QPainterPath(QPointF(cx, cy))
        path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), 90 - ang, 55)
        path.closeSubpath()
        g = QColor(color)
        g.setAlpha(70)
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        p.drawPath(path)
        rad = math.radians(90 - ang)
        p.setPen(QPen(QColor(255, 255, 255, 220), 2 * s))
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(rad) * r, cy - math.sin(rad) * r))
        if sweep > 0.55:                                   # blip on the shooter
            b = _clamp((sweep - 0.55) / 0.2)
            p.setBrush(QColor(255, 255, 255, int(230 * b)))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), 4.5 * s, 4.5 * s)
        if prog > 0.76:
            _tag(p, sty, cx - _label_w(sty, name, s) / 2, cy + r + 8 * s, 30 * s, name, color, s,
                 _clamp((prog - 0.76) / 0.2))

    elif effect == "reticle":
        n = 6
        for i in range(n):
            t = stagger(prog, i, n, overlap=0.6)
            if t <= 0:
                continue
            k = ease_back(t)
            # each piece is one side of a hexagon: sat on the apothem, lying along the side
            ang = math.radians(60 * i - 90)
            apo = half * 1.12 * k
            side = half * 1.12 / math.cos(math.radians(30)) * 0.5      # half a side length
            x, y = cx + math.cos(ang) * apo, cy + math.sin(ang) * apo
            c = QColor(color)
            c.setAlpha(int(240 * _clamp(t * 2)))
            p.setPen(QPen(c, 3 * s, Qt.SolidLine, Qt.FlatCap))
            p.save()
            p.translate(x, y)
            p.rotate(60 * i + 120 * (1 - t))
            p.drawLine(QPointF(-side, 0), QPointF(side, 0))
            p.restore()
        if prog > 0.45:
            t = _clamp((prog - 0.45) / 0.25)
            p.setPen(QPen(QColor(255, 255, 255, int(200 * t)), 1.4 * s))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), half * 0.2, half * 0.2)
            rng = random.Random(int(prog * 30))
            from .overlay import draw_text
            f = sty.font(11 * s, "b")
            for i, dy in enumerate((-0.55, 0.0, 0.55)):
                txt = f"{rng.randint(10, 99)}" if prog < 0.78 else ("ID", "OK", "TRK")[i]
                draw_text(p, cx + half * 1.35, cy + dy * half, txt, f,
                          QColor(235, 240, 248, int(190 * t)), Qt.AlignLeft)
        if prog > 0.66:
            _tag(p, sty, cx - _label_w(sty, name, s) / 2, cy + half * 1.45, 30 * s, name, color, s,
                 _clamp((prog - 0.66) / 0.24))

    elif effect == "dossier":
        k = ease_out(_clamp(prog / 0.5))
        off = (1 - k) * region.width() * 0.6
        c = QColor(color)
        c.setAlpha(int(235 * _clamp(prog / 0.15)))
        p.setPen(QPen(c, 3 * s))
        for sx, o in ((-1, -off), (1, off)):
            x = cx + sx * half + o
            p.drawLine(QPointF(x, cy - half), QPointF(x, cy + half))
            p.setPen(QPen(QColor(255, 255, 255, c.alpha()), 1.6 * s))
            p.drawLine(QPointF(x, cy - half), QPointF(x + sx * half * 0.22, cy - half))
            p.drawLine(QPointF(x, cy + half), QPointF(x + sx * half * 0.22, cy + half))
            p.setPen(QPen(c, 3 * s))
        if prog > 0.45:                                    # leader line draws out, tag unrolls on it
            t = ease_out(_clamp((prog - 0.45) / 0.3))
            x0 = cx + half
            lx = x0 + half * 0.75 * t
            p.setPen(QPen(QColor(255, 255, 255, 220), 1.8 * s))
            p.drawLine(QPointF(x0, cy), QPointF(lx, cy))
            if prog > 0.58:
                tt = _clamp((prog - 0.58) / 0.3)
                w = _label_w(sty, name, s)
                p.save()
                p.setClipRect(QRectF(lx, cy - 24 * s, w * ease_out(tt), 48 * s))
                _tag(p, sty, lx, cy - 15 * s, 30 * s, name, color, s, 1.0)
                p.restore()
                if sub and tt > 0.5:
                    from .overlay import draw_text
                    draw_text(p, lx + 2 * s, cy + 20 * s, sub, sty.font(13 * s, "b"),
                              QColor(235, 240, 248, int(220 * _clamp((tt - 0.5) * 2))), Qt.AlignLeft)
    p.restore()


# =============================================================================================
# HUD element intros
# =============================================================================================
class Pass:
    """One drawing pass of an element: how see-through, moved, clipped and tinted it is."""

    __slots__ = ("alpha", "transform", "clip", "tint")

    def __init__(self, alpha=1.0, transform=None, clip=None, tint=None):
        self.alpha, self.transform, self.clip, self.tint = alpha, transform, clip, tint


def hud_passes(effect: str, prog: float, rect: QRectF, region: QRectF, seed: int = 0,
               amount: float = 1.0) -> List[Pass]:
    """How one HUD element should be drawn at `prog` of its arrival. An empty list means skip it."""
    prog = _clamp(prog)
    if effect == "none" or prog >= 1.0:
        return [Pass()]
    if prog <= 0.0:
        return []
    cx, cy = rect.center().x(), rect.center().y()

    if effect == "slide":
        k = ease_out(prog)
        from_left = cx < region.center().x()
        dx = (-1 if from_left else 1) * (1 - k) * (region.width() * 0.35 + rect.width()) * amount
        t = QTransform()
        t.translate(dx, 0)
        return [Pass(alpha=_clamp(prog * 2.2), transform=t)]

    if effect == "typewriter":
        w = rect.width() * ease_out(prog)
        clip = QRectF(rect.left() - 2, rect.top() - 4, w + 2, rect.height() + 8)
        return [Pass(alpha=1.0, clip=clip)]

    if effect == "glitch":
        if prog > 0.75:
            return [Pass(alpha=1.0)]
        rng = random.Random(seed * 977 + int(prog * 24))
        amp = (1 - prog) * rect.height() * 0.5 * amount
        out = []
        for tint, mul in ((QColor(255, 60, 90, 150), -1), (QColor(60, 220, 255, 150), 1)):
            t = QTransform()
            t.translate(rng.uniform(-amp, amp) + mul * amp * 0.5, rng.uniform(-amp, amp) * 0.3)
            out.append(Pass(alpha=0.55 * prog, transform=t, tint=tint))
        t = QTransform()
        t.translate(rng.uniform(-amp, amp) * 0.4, 0)
        out.append(Pass(alpha=_clamp(prog * 1.6), transform=t))
        return out

    if effect == "wipe":
        k = ease_out(prog)
        clip = QRectF(rect.left() - 2, rect.top() - 4, rect.width() * k + 2, rect.height() + 8)
        return [Pass(alpha=1.0, clip=clip)]

    if effect == "build":
        if prog < 0.45:                                   # frame grows out from the middle
            k = ease_out(prog / 0.45)
            t = QTransform()
            t.translate(cx, cy)
            t.scale(max(0.02, k), 1.0)
            t.translate(-cx, -cy)
            return [Pass(alpha=0.55, transform=t)]
        return [Pass(alpha=_clamp((prog - 0.45) / 0.35))]

    if effect == "dropin":
        k = ease_back(prog, 1.5)
        t = QTransform()
        t.translate(0, -(1 - k) * rect.height() * 2.2 * amount)
        return [Pass(alpha=_clamp(prog * 2.2), transform=t)]

    return [Pass()]


def cursor_rect(effect: str, prog: float, rect: QRectF) -> Optional[QRectF]:
    """The little block that follows a typewriter reveal."""
    if effect != "typewriter" or not (0.0 < prog < 1.0):
        return None
    x = rect.left() + rect.width() * ease_out(prog)
    return QRectF(x, rect.top() + rect.height() * 0.18, max(2.0, rect.height() * 0.08),
                  rect.height() * 0.64)
