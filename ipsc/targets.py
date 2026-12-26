"""Target drawings for the end screen, with the shooter's hits written into the zones."""
from __future__ import annotations

import random
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

from .i18n import vt as _vt

# IPSC / USPSA metric target, traced from the official outline (width 1, height 1.271)
IPSC_RATIO = 1.271
_T_OUTER = [(-0.169, 0), (0.169, 0), (0.5, 0.332), (0.5, 0.668), (0.169, 1), (-0.169, 1), (-0.5, 0.668), (-0.5, 0.332)]
_T_C = [(-0.169, 0), (0.169, 0), (0.33, 0.332), (0.33, 0.59), (0.11, 0.789), (-0.11, 0.789), (-0.33, 0.59),
        (-0.33, 0.332)]
_T_A = [(-0.054, 0.047), (0.054, 0.047), (0.166, 0.327), (0.166, 0.483), (0.054, 0.607), (-0.054, 0.607),
        (-0.166, 0.483), (-0.166, 0.327)]

# IDPA target, simplified to its proportions: 18" x 30" body + head, -0 circles, -1 band, -3 outside
IDPA_RATIO = 1.65


MAX_HOLES = 60          # a stage with more hits than this just shows the first few dozen


def _scaled(poly: QPolygonF, k: float) -> QPolygonF:
    """The polygon grown or shrunk about its own centre, to keep holes clear of the zone lines."""
    cx = sum(pt.x() for pt in poly) / max(1, poly.count())
    cy = sum(pt.y() for pt in poly) / max(1, poly.count())
    return QPolygonF([QPointF(cx + (pt.x() - cx) * k, cy + (pt.y() - cy) * k) for pt in poly])


def _scatter(rng, n, inside, outside, box, inset=0.92, grow=1.10, apart=0.042,
             ratio=1.0) -> List[Tuple[float, float]]:
    """n points inside `inside` but not in `outside`, inside the (x0, y0, x1, y1) box.

    `apart` keeps the holes from landing on top of each other; it is relaxed if the zone is too
    crowded to honour it.
    """
    if n <= 0:
        return []
    keep = _scaled(inside, inset) if isinstance(inside, QPolygonF) else inside
    skip = _scaled(outside, grow) if isinstance(outside, QPolygonF) else outside
    if callable(inside):            # a disc: pull the samples in from the rim instead
        keep = lambda pt, f=inside: f(QPointF(pt.x() / inset, pt.y())) and f(pt)      # noqa: E731
    x0, y0, x1, y1 = box
    out, tries = [], 0
    budget = n * 600
    while len(out) < n and tries < budget:
        tries += 1
        gap = apart * (1.0 if tries < budget * 0.5 else 0.45)     # crowded zone: let them sit closer
        pt = QPointF(rng.uniform(x0, x1), rng.uniform(y0, y1))
        if any((pt.x() - px) ** 2 + ((pt.y() - py) * ratio) ** 2 < gap ** 2 for px, py in out):
            continue
        if callable(keep):
            if not keep(pt):
                continue
        elif not keep.containsPoint(pt, Qt.OddEvenFill):
            continue
        if skip is not None:
            if callable(skip):
                if skip(pt):
                    continue
            elif skip.containsPoint(pt, Qt.OddEvenFill):
                continue
        out.append((pt.x(), pt.y()))
    return out


def hole_layout(kind: str, sh, seed: str = "") -> List[Tuple[str, float, float]]:
    """Where each hit sits on the target, as (zone key, x, y).

    x is a fraction of the target's width measured from its centre line (-0.5 .. 0.5) and y a
    fraction of its height from the top (0 .. 1), the same units `draw_target` draws in.

    Deterministic for a given shooter and target, so the holes don't jump about between frames.
    """
    rng = random.Random(f"{kind}|{seed}|{getattr(sh, 'alpha', 0)}|{getattr(sh, 'charlie', 0)}|"
                        f"{getattr(sh, 'delta', 0)}|{getattr(sh, 'idpa_down0', 0)}|"
                        f"{getattr(sh, 'idpa_down1', 0)}|{getattr(sh, 'idpa_down3', 0)}")
    holes: List[Tuple[str, float, float]] = []
    ratio = target_ratio(kind)

    def disc(cx, cy, r_w):
        """A circle of radius r_w * width, written in these units (so an ellipse in y)."""
        ry = r_w / ratio
        return lambda pt: ((pt.x() - cx) / r_w) ** 2 + ((pt.y() - cy) / ry) ** 2 <= 1.0

    if kind in ("ipsc", "ipsc_mini", "uspsa", "sra"):
        outer = _poly(_T_OUTER, 0.0, 0.0, 1.0, 1.0)
        cz = _poly(_T_C, 0.0, 0.0, 1.0, 1.0)
        az = _poly(_T_A, 0.0, 0.0, 1.0, 1.0)
        for zone, n, keep, skip, box in (
                ("A", sh.alpha, az, None, (-0.17, 0.05, 0.17, 0.61)),
                ("C", sh.charlie, cz, az, (-0.34, 0.0, 0.34, 0.79)),
                ("D", sh.delta, outer, cz, (-0.5, 0.0, 0.5, 1.0))):
            holes += [(zone, x, y) for x, y in _scatter(rng, min(int(n), MAX_HOLES), keep, skip, box,
                                                        ratio=ratio)]
    elif kind == "idpa":
        bt = 0.2
        r0, chest_y = 0.235, bt + 0.22
        chest = disc(0.0, chest_y, r0)
        m1 = QPolygonF([QPointF(-0.39, bt + 0.07), QPointF(0.39, bt + 0.07),
                        QPointF(0.39, bt + 0.57), QPointF(-0.39, bt + 0.57)])
        body = QPolygonF([QPointF(-0.30, bt), QPointF(0.30, bt), QPointF(0.5, bt + 0.1),
                          QPointF(0.5, 1.0), QPointF(-0.5, 1.0), QPointF(-0.5, bt + 0.1)])
        for zone, n, keep, skip, box in (
                ("0", sh.idpa_down0, chest, None, (-r0, chest_y - r0 / ratio, r0, chest_y + r0 / ratio)),
                ("1", sh.idpa_down1, m1, chest, (-0.39, bt + 0.07, 0.39, bt + 0.57)),
                ("3", sh.idpa_down3, body, m1, (-0.5, bt, 0.5, 1.0))):
            holes += [(zone, x, y) for x, y in _scatter(rng, min(int(n), MAX_HOLES), keep, skip, box,
                                                        ratio=ratio)]
    elif kind == "steel":
        n = min(int(sh.alpha + sh.charlie + sh.delta), MAX_HOLES)
        px, py, pr = 0.24, 0.45, 0.2
        plate = disc(px, py, pr)
        holes += [("A", x, y) for x, y in _scatter(rng, n, plate, None,
                                                   (px - pr, py - pr / ratio, px + pr, py + pr / ratio),
                                                   ratio=ratio)]
    rng.shuffle(holes)          # land all over the target rather than zone by zone
    return holes


def _draw_hole(p: QPainter, x: float, y: float, r: float, land: float = 1.0):
    """One bullet hole. `land` < 1 is the moment it is punched through."""
    k = 1.0 + 2.2 * (1.0 - land) ** 2 if land < 1 else 1.0
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(28, 24, 22, 235))                     # torn edge
    p.drawEllipse(QPointF(x, y), r * 1.32 * k, r * 1.32 * k)
    p.setBrush(QColor(0, 0, 0, 255))
    p.drawEllipse(QPointF(x, y), r * k, r * k)
    if land < 1:                                            # ring flying off as it lands
        a = int(200 * (1 - land))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 236, 190, a), max(1.0, r * 0.5)))
        p.drawEllipse(QPointF(x, y), r * (1.6 + 3.4 * (1 - land)), r * (1.6 + 3.4 * (1 - land)))
    p.restore()


def landed_counts(layout, progress: float) -> dict:
    """How many hits have landed per zone at this point in the animation."""
    counts = {}
    if not layout:
        return counts
    n = len(layout)
    f = max(0.0, min(1.0, progress)) * n
    done = int(f)
    for i, (zone, _x, _y) in enumerate(layout):
        if i < done or (i == done and f - done > 0.02):
            counts[zone] = counts.get(zone, 0) + 1
        elif i >= done:
            break
    return counts


def draw_holes(p: QPainter, kind: str, cx: float, top: float, w: float, h: float, s: float,
               layout, progress: float) -> dict:
    """Punch the landed holes into the target; returns how many have landed per zone."""
    counts = {}
    if not layout:
        return counts
    n = len(layout)
    f = max(0.0, min(1.0, progress)) * n
    done = int(f)
    frac = f - done
    r = max(1.6, w * 0.016)
    for i, (zone, x, y) in enumerate(layout):
        if i < done:
            land = 1.0
        elif i == done and frac > 0.02:
            land = frac
        else:
            break
        _draw_hole(p, cx + x * w, top + y * h, r, land)
        counts[zone] = counts.get(zone, 0) + 1
    return counts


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


def _centred_text(p, sty, cx, ymid, txt, px, color, s, w_max=None, halo=None):
    f = sty.font(px * s, "xb", italic=False)
    from .overlay import draw_text, text_box_h, text_w
    while w_max and text_w(f, txt) > w_max and f.pixelSize() > 8:
        f.setPixelSize(f.pixelSize() - 1)
    y = ymid - text_box_h(f) / 2
    if halo is not None:
        # The counts sit on top of the bullet holes, which are black: without a dark rim behind pale
        # text, and pale text in front, the numbers vanish into the holes.
        d = max(1.5, 0.055 * f.pixelSize())
        for dx, dy in ((-d, 0), (d, 0), (0, -d), (0, d), (-d, -d), (d, -d), (-d, d), (d, d)):
            draw_text(p, cx + dx, y + dy, txt, f, halo, Qt.AlignHCenter)
    draw_text(p, cx, y, txt, f, color, Qt.AlignHCenter)


def draw_target(p: QPainter, sty, kind: str, cx: float, top: float, w: float, sh, s: float,
                custom: Optional[QImage] = None, holes: Optional[float] = None, seed: str = "") -> float:
    """Draw the chosen target centred on cx; returns the bottom y.

    `holes` animates the hits as bullet holes punched through the target: 0 = none yet, 1 = all of
    them. Left as None the target is drawn plain, with the totals written in the zones as before.
    """
    ink = QColor(255, 250, 240)                 # the zone counts, read over holes as well as card
    halo = QColor(0, 0, 0, 225)
    edge = QPen(QColor(0, 0, 0, 200), 2.5 * s)
    h = w * target_ratio(kind, custom)
    layout = hole_layout(kind, sh, seed) if holes is not None else None
    shown = landed_counts(layout, holes) if layout is not None else None

    def cnt(zone, full):
        return full if shown is None else shown.get(zone, 0)

    p.save()
    if kind in ("ipsc", "ipsc_mini", "uspsa", "sra"):
        outer, cz, az = _poly(_T_OUTER, cx, top, w, h), _poly(_T_C, cx, top, w, h), _poly(_T_A, cx, top, w, h)
        for poly, col in ((outer, sty.col("zone_d")), (cz, sty.col("zone_c")), (az, sty.col("zone_a"))):
            p.setPen(edge)
            p.setBrush(col)
            p.drawPolygon(poly)
        from .overlay import draw_text
        fl = sty.font(19 * s, "xb", italic=False)
        # These sat in near-black and disappeared into the bullet holes punched over them. Pale with
        # a dark rim reads on the card, on the zone colours and over a hole alike.
        zink, zhalo = QColor(255, 248, 236, 235), QColor(0, 0, 0, 170)
        for x, t in ((-0.415, "D"), (-0.248, "C"), (0.248, "C"), (0.415, "D")):
            for dx, dy in ((-1.3 * s, 0), (1.3 * s, 0), (0, -1.3 * s), (0, 1.3 * s)):
                draw_text(p, cx + x * w + dx, top + 0.40 * h + dy, t, fl, zhalo, Qt.AlignHCenter)
            draw_text(p, cx + x * w, top + 0.40 * h, t, fl, zink, Qt.AlignHCenter)
        _centred_text(p, sty, cx, top + 0.36 * h, f"{cnt('A', sh.alpha)}A", 44, ink, s, w * 0.28, halo)
        _centred_text(p, sty, cx, top + 0.695 * h, f"{cnt('C', sh.charlie)}C", 34, ink, s, w * 0.36, halo)
        _centred_text(p, sty, cx, top + 0.885 * h, f"{cnt('D', sh.delta)}D", 30, ink, s, w * 0.42, halo)
        if kind == "ipsc_mini":
            _centred_text(p, sty, cx, top + 0.18 * h, _vt("MINI"), 13, QColor(255, 248, 236, 220), s,
                          halo=QColor(0, 0, 0, 170))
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
        _centred_text(p, sty, cx, chest.y(), f"{cnt('0', sh.idpa_down0)}×0", 34, ink, s, r0 * 1.8, halo)
        _centred_text(p, sty, cx, bt + h * 0.5, f"{cnt('1', sh.idpa_down1)}×−1", 28, ink, s, w * 0.6, halo)
        _centred_text(p, sty, cx, top + h * 0.86, f"{cnt('3', sh.idpa_down3)}×−3", 28, ink, s, w * 0.8, halo)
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
        hits = cnt("A", sh.alpha + sh.charlie + sh.delta)
        _centred_text(p, sty, plate.x(), plate.y(), f"{hits}", 40, ink, s)
        _centred_text(p, sty, cx, top + h * 0.98, _vt("STEEL HITS"), 16, sty.col("label"), s)
    elif kind == "custom" and custom is not None and not custom.isNull():
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(cx - w / 2, top, w, h), custom)
    if layout:
        draw_holes(p, kind, cx, top, w, h, s, layout, holes)
    p.restore()
    return top + h


def zone_legend(sport: str, sh):
    """(label, value, colour key) chips under the target."""
    if sport == "IDPA":
        return [("−0", sh.idpa_down0, "zone_a"), ("−1", sh.idpa_down1, "zone_c"), ("−3", sh.idpa_down3, "zone_d"),
                (_vt("MISS"), sh.idpa_miss, "shot"), (_vt("PE"), sh.idpa_pe, "shot"), (_vt("HNT"), sh.idpa_hnt, "shot")]
    return [("A", sh.alpha, "zone_a"), ("C", sh.charlie, "zone_c"), ("D", sh.delta, "zone_d"),
            ("M", sh.mike, "shot"), (_vt("NS"), sh.no_shoot, "shot"), (_vt("PROC"), sh.procedurals, "shot")]
