"""Target drawings for the end screen, with the shooter's hits written into the zones."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

# IPSC / USPSA metric target, traced from the official outline (width 1, height 1.271)
IPSC_RATIO = 1.271
_T_OUTER = [(-0.169, 0), (0.169, 0), (0.5, 0.332), (0.5, 0.668), (0.169, 1), (-0.169, 1), (-0.5, 0.668), (-0.5, 0.332)]
_T_C = [(-0.169, 0), (0.169, 0), (0.33, 0.332), (0.33, 0.59), (0.11, 0.789), (-0.11, 0.789), (-0.33, 0.59),
        (-0.33, 0.332)]
_T_A = [(-0.054, 0.047), (0.054, 0.047), (0.166, 0.327), (0.166, 0.483), (0.054, 0.607), (-0.054, 0.607),
        (-0.166, 0.483), (-0.166, 0.327)]

# IDPA target, simplified to its proportions: 18" x 30" body + head, -0 circles, -1 band, -3 outside
IDPA_RATIO = 1.65


def target_ratio(kind: str, custom: Optional[QImage] = None) -> float:
    if kind == "idpa":
        return IDPA_RATIO
    if kind == "steel":
        return 1.0
    if kind == "custom" and custom is not None and not custom.isNull():
        return custom.height() / max(1, custom.width())
    return IPSC_RATIO


def _poly(pts, cx, top, w, h) -> QPolygonF:
    return QPolygonF([QPointF(cx + x * w, top + y * h) for x, y in pts])


def _centred_text(p, sty, cx, ymid, txt, px, color, s, w_max=None):
    f = sty.font(px * s, "xb", italic=False)
    from .overlay import draw_text, text_box_h, text_w
    while w_max and text_w(f, txt) > w_max and f.pixelSize() > 8:
        f.setPixelSize(f.pixelSize() - 1)
    draw_text(p, cx, ymid - text_box_h(f) / 2, txt, f, color, Qt.AlignHCenter)


def draw_target(p: QPainter, sty, kind: str, cx: float, top: float, w: float, sh, s: float,
                custom: Optional[QImage] = None) -> float:
    """Draw the chosen target centred on cx; returns the bottom y."""
    ink = QColor(10, 10, 10)
    edge = QPen(QColor(0, 0, 0, 200), 2.5 * s)
    h = w * target_ratio(kind, custom)
    p.save()
    if kind in ("ipsc", "ipsc_mini", "uspsa", "sra"):
        outer, cz, az = _poly(_T_OUTER, cx, top, w, h), _poly(_T_C, cx, top, w, h), _poly(_T_A, cx, top, w, h)
        for poly, col in ((outer, sty.col("zone_d")), (cz, sty.col("zone_c")), (az, sty.col("zone_a"))):
            p.setPen(edge)
            p.setBrush(col)
            p.drawPolygon(poly)
        from .overlay import draw_text
        fl = sty.font(19 * s, "xb", italic=False)
        for x, t in ((-0.415, "D"), (-0.248, "C"), (0.248, "C"), (0.415, "D")):
            draw_text(p, cx + x * w, top + 0.40 * h, t, fl, QColor(0, 0, 0, 150), Qt.AlignHCenter)
        _centred_text(p, sty, cx, top + 0.36 * h, f"{sh.alpha}A", 44, ink, s, w * 0.28)
        _centred_text(p, sty, cx, top + 0.695 * h, f"{sh.charlie}C", 34, ink, s, w * 0.36)
        _centred_text(p, sty, cx, top + 0.885 * h, f"{sh.delta}D", 30, ink, s, w * 0.42)
        if kind == "ipsc_mini":
            _centred_text(p, sty, cx, top + 0.18 * h, "MINI", 13, QColor(0, 0, 0, 160), s)
    elif kind == "idpa":
        # body: head box on top, shoulders, torso
        hw = w * 0.34
        head = QRectF(cx - hw / 2, top, hw, h * 0.2)
        body = QPainterPath()
        bt = top + h * 0.2
        body.moveTo(cx - w * 0.30, bt)
        body.lineTo(cx + w * 0.30, bt)
        body.lineTo(cx + w * 0.5, bt + h * 0.1)
        body.lineTo(cx + w * 0.5, top + h)
        body.lineTo(cx - w * 0.5, top + h)
        body.lineTo(cx - w * 0.5, bt + h * 0.1)
        body.closeSubpath()
        p.setPen(edge)
        p.setBrush(sty.col("zone_d"))                      # -3
        p.drawPath(body)
        p.drawRoundedRect(head, 4 * s, 4 * s)
        minus1 = QRectF(cx - w * 0.39, bt + h * 0.07, w * 0.78, h * 0.5)
        p.setBrush(sty.col("zone_c"))                      # -1
        p.drawRect(minus1)
        p.setBrush(sty.col("zone_a"))                      # -0 chest and head circles
        r0 = w * 0.235
        chest = QPointF(cx, bt + h * 0.22)
        p.drawEllipse(chest, r0, r0)
        p.drawEllipse(QPointF(cx, top + h * 0.1), hw * 0.3, hw * 0.3)
        _centred_text(p, sty, cx, chest.y(), f"{sh.idpa_down0}×0", 34, ink, s, r0 * 1.8)
        _centred_text(p, sty, cx, bt + h * 0.5, f"{sh.idpa_down1}×−1", 28, ink, s, w * 0.6)
        _centred_text(p, sty, cx, top + h * 0.86, f"{sh.idpa_down3}×−3", 28, ink, s, w * 0.8)
    elif kind == "steel":
        # popper + round plate
        pc = QPointF(cx - w * 0.22, top + h * 0.32)
        p.setPen(edge)
        p.setBrush(sty.col("zone_a"))
        p.drawEllipse(pc, w * 0.14, w * 0.14)
        p.drawRect(QRectF(pc.x() - w * 0.07, pc.y() + w * 0.12, w * 0.14, h * 0.38))
        p.drawRect(QRectF(pc.x() - w * 0.16, top + h * 0.86, w * 0.32, h * 0.06))
        plate = QPointF(cx + w * 0.24, top + h * 0.45)
        p.drawEllipse(plate, w * 0.2, w * 0.2)
        p.drawRect(QRectF(plate.x() - w * 0.02, plate.y() + w * 0.2, w * 0.04, h * 0.3))
        hits = sh.alpha + sh.charlie + sh.delta
        _centred_text(p, sty, plate.x(), plate.y(), f"{hits}", 40, ink, s)
        _centred_text(p, sty, cx, top + h * 0.98, "STEEL HITS", 16, sty.col("label"), s)
    elif kind == "custom" and custom is not None and not custom.isNull():
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(cx - w / 2, top, w, h), custom)
    p.restore()
    return top + h


def zone_legend(sport: str, sh):
    """(label, value, colour key) chips under the target."""
    if sport == "IDPA":
        return [("−0", sh.idpa_down0, "zone_a"), ("−1", sh.idpa_down1, "zone_c"), ("−3", sh.idpa_down3, "zone_d"),
                ("MISS", sh.idpa_miss, "shot"), ("PE", sh.idpa_pe, "shot"), ("HNT", sh.idpa_hnt, "shot")]
    return [("A", sh.alpha, "zone_a"), ("C", sh.charlie, "zone_c"), ("D", sh.delta, "zone_d"),
            ("M", sh.mike, "shot"), ("NS", sh.no_shoot, "shot"), ("PROC", sh.procedurals, "shot")]
