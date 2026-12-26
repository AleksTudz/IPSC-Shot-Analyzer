"""The hit factor gauge, in five styles. The figures come from hitfactor.py; this only draws them."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from .i18n import vt as _vt
from . import hitfactor, scoring

RED, YELLOW, GREEN = QColor("#E2473B"), QColor("#F0B429"), QColor("#3DBB6C")
SIZE = {"speedometer": (300, 270), "ring": (250, 250), "bar": (340, 104), "graph": (360, 190), "number": (250, 112)}
SWEEP = 240.0                      # degrees from one end of the speedometer to the other


def _mix(a: QColor, b: QColor, k: float) -> QColor:
    return QColor(*[int(u + (v - u) * k) for u, v in zip(a.getRgb()[:3], b.getRgb()[:3])])


def heat(v: float, ref: float) -> QColor:
    """Red, yellow or green, blending where they meet."""
    q, lo, hi = v / ref, hitfactor.LOW, hitfactor.HIGH
    if q < 0.8 * lo:
        return RED
    if q < 1.2 * lo:
        return _mix(RED, YELLOW, (q - 0.8 * lo) / (0.4 * lo))
    if q < 0.9 * hi:
        return YELLOW
    return _mix(YELLOW, GREEN, min(1.0, (q - 0.9 * hi) / (0.2 * hi)))


class _Draw:
    def __init__(self, p, rc, el, s, x, y, w, h, run, scale):
        from . import overlay
        self.o, self.p, self.sty, self.s = overlay, p, rc.sty, s
        self.x, self.y, self.w, self.h = x, y, w, h
        self.run, self.t = run, rc.tau
        self.top, self.step, self.ref = scale
        self.v, self.pos = run.at(rc.tau), run.smooth(rc.tau)
        self.color = heat(self.pos, self.ref)
        self.pace = isinstance(run, hitfactor.Pace)
        style = el.params.get("style")
        self.cap = _vt(el.params.get("label") or "") or (_vt("PACE NOW") if self.pace and style == "number" else _vt("HIT FACTOR"))
        self.show_points = el.params.get("points", True)
        self.zones = [(0.0, hitfactor.LOW * self.ref / self.top, RED),
                      (hitfactor.LOW * self.ref / self.top, hitfactor.HIGH * self.ref / self.top, YELLOW),
                      (hitfactor.HIGH * self.ref / self.top, 1.0, GREEN)]

    def part(self, v):
        return max(0.0, min(1.0, v / self.top))

    def text(self, x, y, txt, px, align=Qt.AlignHCenter, w="sb", col="label", max_w=None):
        f = self.sty.font(px * self.s, w, spacing=(1.2 if w == "sb" else 0) * self.s)
        self.o.draw_text(self.p, x, y, txt, f, self.sty.col(col), align, max_w=max_w, shrink=max_w is not None)

    def number(self, x, y, px, align=Qt.AlignHCenter):
        self.text(x, y, f"{self.v:.2f}", px, align, "xb", "text")

    def points(self, y, px=15):
        if self.show_points:
            got = f"{self.run.points_at(self.t):.0f}"
            top = f" / {self.run.max_points:.0f}" if self.run.max_points else ""
            self.text(self.x + self.w / 2, y, f"{got}{top} P", px)

    # ------------------------------------------------------------------ the five
    def speedometer(self):
        p, s, c, r = self.p, self.s, QPointF(self.x + self.w / 2, self.y + 155 * self.s), 108 * self.s
        self.text(c.x(), self.y + 10 * s, self.cap, 15, max_w=self.w * 0.62)
        box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        first = 90 + SWEEP / 2                       # Qt counts anticlockwise from three o'clock

        def at(q, radius):
            a = math.radians(first - q * SWEEP)
            return QPointF(c.x() + radius * math.cos(a), c.y() - radius * math.sin(a))
        p.setBrush(Qt.NoBrush)
        for a, b, col in self.zones:
            p.setPen(QPen(col, 11 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(box, int((first - a * SWEEP - 0.8) * 16), int(-((b - a) * SWEEP - 1.6) * 16))
        f = self.sty.font(14 * s, "sb", italic=False)
        for i in range(int(self.top / self.step + 1e-6) + 1):
            q = i * self.step / self.top
            p.setPen(QPen(QColor(255, 255, 255, 190), 2 * s))
            p.drawLine(at(q, r - 6 * s), at(q, r - 15 * s))
            m = at(q, r - 29 * s)
            self.o.draw_text(p, m.x(), m.y() - self.o.text_box_h(f) / 2, f"{i * self.step:g}", f,
                             self.sty.col("label"), Qt.AlignHCenter)
        a = math.radians(first - self.part(self.pos) * SWEEP)
        side = QPointF(math.sin(a), math.cos(a)) * 5 * s
        p.setPen(QPen(QColor(0, 0, 0, 140), 1.5 * s))
        p.setBrush(self.color)
        p.drawPolygon(QPolygonF([c + side, at(self.part(self.pos), r - 10 * s), c - side]))
        p.setPen(QPen(self.color, 3 * s))
        p.setBrush(QColor(18, 18, 16))
        p.drawEllipse(c, 8 * s, 8 * s)
        self.number(c.x(), self.y + 168 * s, 50)
        self.points(self.y + 232 * s)
        if self.pace:
            p.setPen(QPen(QColor(255, 255, 255), 4 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(at(self.part(self.run.final), r - 9 * s), at(self.part(self.run.final), r + 12 * s))

    def ring(self):
        p, s, c, r = self.p, self.s, QPointF(self.x + self.w / 2, self.y + self.h / 2), 96 * self.s
        box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 38), 16 * s))
        p.drawEllipse(box)
        if self.pos > 0:
            p.setPen(QPen(self.color, 16 * s, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(box, 90 * 16, int(-self.part(self.pos) * 360 * 16))
        if self.pace:
            a = math.radians(90 - self.part(self.run.final) * 360)
            d = QPointF(math.cos(a), -math.sin(a))
            p.setPen(QPen(QColor(255, 255, 255), 4 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(c + d * (r - 11 * s), c + d * (r + 11 * s))
        self.text(c.x(), self.y + 76 * s, self.cap, 14, max_w=140 * s)
        self.number(c.x(), self.y + 92 * s, 52)
        self.points(self.y + 156 * s, 14)

    def bar(self):
        p, s, x, y, w = self.p, self.s, self.x, self.y, self.w
        self.text(x + 36 * s, y + 22 * s, self.cap, 15, Qt.AlignLeft, max_w=w * 0.42)
        self.number(x + w - 18 * s, y + 8 * s, 42, Qt.AlignRight)
        left, wide, ty = x + 18 * s, w - 36 * s, y + 70 * s
        for a, b, col in self.zones:
            p.fillRect(QRectF(left + a * wide + s, ty, (b - a) * wide - 2 * s, 9 * s), col)
        if self.pace:
            p.fillRect(QRectF(left + self.part(self.run.final) * wide - 2 * s, ty - 7 * s, 4 * s, 20 * s),
                       QColor(255, 255, 255))
        m = left + self.part(self.pos) * wide
        p.setPen(QPen(QColor(0, 0, 0, 170), 1.5 * s))
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(QPolygonF([QPointF(m, ty + 4 * s), QPointF(m - 9 * s, ty + 22 * s), QPointF(m + 9 * s, ty + 22 * s)]))

    def graph(self):
        p, s, run = self.p, self.s, self.run
        self.text(self.x + 44 * s, self.y + 20 * s, self.cap, 15, Qt.AlignLeft, max_w=self.w * 0.42)
        self.number(self.x + self.w - 18 * s, self.y + 6 * s, 42, Qt.AlignRight)
        a = QRectF(self.x + 18 * s, self.y + 64 * s, self.w - 36 * s, self.h - 82 * s)

        def at(t, v):
            return QPointF(a.left() + t / run.end * a.width(), a.bottom() - self.part(v) * a.height())
        p.setPen(QPen(QColor(255, 255, 255, 40), 1.2 * s))
        for i in range(int(self.top / self.step + 1e-6) + 1):
            p.drawLine(at(0, i * self.step), at(run.end, i * self.step))
        now = max(0.0, min(self.t, run.end))
        if now <= 0:
            return
        line = QPainterPath(at(0, 0))
        fine = run.end / 240
        times = sorted({i * fine for i in range(1, int(now / fine) + 1)}
                       | {q for shot in run.shots for q in (shot - 1e-4, shot) if 0 < q <= now} | {now})
        for t in times:
            line.lineTo(at(t, run.smooth(t) if self.pace else run.at(t)))
        col = QLinearGradient(0, a.top(), 0, a.bottom())
        for i in range(17):
            col.setColorAt(i / 16, heat((1 - i / 16) * self.top, self.ref))
        under = QPainterPath(line)
        under.lineTo(at(now, 0))
        under.closeSubpath()
        p.save()
        p.setOpacity(p.opacity() * 0.22)
        p.fillPath(under, QBrush(col))
        p.restore()
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QBrush(col), 3.4 * s, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(line)
        if self.pace and now > run.shots[0]:             # and the hit factor so far, to read it against
            mean = QPainterPath(at(run.shots[0], run.at(run.shots[0])))
            for t in times:
                if t > run.shots[0]:
                    mean.lineTo(at(t, run.at(t)))
            p.setPen(QPen(QColor(255, 255, 255, 220), 2.2 * s, Qt.DashLine, Qt.FlatCap))
            p.drawPath(mean)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(at(now, self.pos if self.pace else self.v), 5 * s, 5 * s)

    def figure(self):
        p, s = self.p, self.s
        self.text(self.x + 44 * s, self.y + 10 * s, self.cap, 15, Qt.AlignLeft, max_w=self.w * 0.7)
        if self.pace:
            self.v = self.pos
        self.number(self.x + 20 * s, self.y + 28 * s, 60, Qt.AlignLeft)
        if self.v > 0 and self.t < self.run.end:
            up = self.run.rising(self.t)
            c, d = QPointF(self.x + self.w - 32 * s, self.y + 66 * s), (-13 if up else 13) * s
            p.setPen(Qt.NoPen)
            p.setBrush(GREEN if up else RED)
            p.drawPolygon(QPolygonF([c + QPointF(0, d), c + QPointF(-14 * s, -0.7 * d), c + QPointF(14 * s, -0.7 * d)]))


def draw(p, rc, el, s, x=None, y=None):
    """Nothing at all in sports without a hit factor, or before there are hits or points to show."""
    pace = el.params.get("shows") == "pace"
    run = hitfactor.run_of(rc.track, pace) if scoring.is_hit_factor(rc.sport) else None
    if run is None:
        return 0.0, 0.0
    style = el.params.get("style", "speedometer")
    style = style if style in SIZE else "speedometer"
    w, h = (q * s for q in SIZE[style])
    if x is None:
        return w, h
    if el.params.get("background", True):
        rc.sty.fill(p, x, y, w, h, rc.sty.col("panel"))
    # two shooters are read against each other, so they share a scale
    both = [r for r in (hitfactor.run_of(t, pace) for t in (rc.tracks or [rc.track])) if r] or [run]
    d = _Draw(p, rc, el, s, x, y, w, h, run, hitfactor.scale(both))
    p.save()
    getattr(d, "figure" if style == "number" else style)()
    p.restore()
    return w, h
