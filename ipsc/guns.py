"""Which weapon each shot was fired with, on stages with more than one, and small silhouettes of them.

The user says from which shot a weapon was used, and it holds until the next change. A weapon is
(silhouette, own name); the name is empty for the ready-made ones, so that they can be translated.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from . import scoring
from .i18n import N_, tr as _tr

SHAPES = {"pistol": N_("Pistol"), "rifle": N_("Rifle"), "shotgun": N_("Shotgun"), "pcc": N_("PCC"),
          "sniper": N_("Sniper rifle"), "mini_rifle": N_("Mini rifle")}
HITS = {"A": "alpha", "C": "charlie", "D": "delta", "M": "mike"}
NEAR = 0.08                 # a shot moved less than this is still the same shot
Gun = Tuple[str, str]


def clean(shape, name="") -> Gun:
    return (shape if shape in SHAPES else "pistol", " ".join(str(name or "").split())[:40])


def title(gun: Gun, say=_tr) -> str:
    return gun[1] or say(SHAPES[gun[0]])


def key(gun: Gun) -> str:
    return "|".join(gun)


# ------------------------------------------------------------------ from which shot
def starts(track) -> Dict[int, Gun]:
    """The shots from which a weapon was used, as the user said."""
    shots, out = track.sorted_shots(), {}
    for t, shape, name in sorted(track.guns, key=lambda q: q[0]):
        i = next((k for k, s in enumerate(shots) if s >= t - NEAR), None)
        if i is not None:
            out[i] = clean(shape, name)
    return out


def of_shots(track) -> List[Optional[Gun]]:
    begin, now, out = starts(track), None, []
    for i in range(len(track.sorted_shots())):
        now = begin.get(i, now)
        out.append(now)
    return out


def changes(track) -> Dict[int, Gun]:
    """The first shot with another weapon than the one before it."""
    if len(track.guns) < 2:
        return {}
    row = of_shots(track)
    return {i: b for i, (a, b) in enumerate(zip(row, row[1:]), 1) if a and b and a != b}


def use_from(track, i: int, gun: Optional[Gun]) -> None:
    """`gun` was used from shot `i` on. None: the same as before it."""
    shots, begin = track.sorted_shots(), starts(track)
    if not 0 <= i < len(shots):
        return
    begin.pop(i, None)
    if gun:
        begin[i] = clean(*gun)
    now, out = None, []
    for k in sorted(begin):
        if begin[k] != now:
            now = begin[k]
            out.append([shots[k], *now])
    track.guns = out
    from . import review
    for k in changes(track):                    # a reload or a split said earlier: it was the change of weapon
        if review.pauses(track).get(k) in ("R", "S", "T"):
            review.set_pause_only(track, k, "")


def used(track) -> List[Gun]:
    return list(dict.fromkeys(g for g in of_shots(track) if g))


# ------------------------------------------------------------------ hits for each
def hits(track, gun: Gun) -> Optional[Dict[str, int]]:
    """As entered, or else as the shots were marked. None when neither has been done."""
    got = track.shooter.gun_hits.get(key(gun))
    if got is not None:
        return {k: int(got.get(k, 0)) for k in HITS}
    from . import review
    mine = [m for m, g in zip(review.marks(track), of_shots(track)) if g == gun]
    return {k: mine.count(k) for k in HITS} if any(mine) else None


def _sum(track) -> Dict[str, int]:
    rows = [hits(track, g) or {} for g in used(track)]
    return {k: sum(r.get(k, 0) for r in rows) for k in HITS}


def _total(track) -> Dict[str, int]:
    return {k: int(getattr(track.shooter, a)) for k, a in HITS.items()}


def off(track) -> bool:
    """Hits have been entered for each weapon, and together they are not the stage's hits."""
    return any(key(g) in track.shooter.gun_hits for g in used(track)) and _sum(track) != _total(track)


def set_hits(track, gun: Gun, kind: str, n: int) -> None:
    """The stage's own hits follow along, unless they have been entered as something else."""
    was, total = _sum(track), _total(track)
    row = hits(track, gun) or dict.fromkeys(HITS, 0)
    row[kind] = int(n)
    track.shooter.gun_hits = {**track.shooter.gun_hits, key(gun): row}
    if total == was or not any(total.values()):
        use_hits(track)


def use_hits(track) -> None:
    """Make the hits for the weapons together the stage's hits."""
    sh = track.shooter
    own = sh.score != 0 and abs(sh.score - scoring.ipsc_points(sh)) > 1e-6      # points typed in by hand stay
    for k, n in _sum(track).items():
        setattr(sh, HITS[k], n)
    if not own:
        sh.score = scoring.ipsc_points(sh)


def facts(track, upto: Optional[int] = None) -> List[dict]:
    """For each weapon: shots, the average split and transition, and hits. `upto`: only the first so many shots."""
    from . import review
    row, g, kinds = of_shots(track), review.gaps(track), review.sorts(track)
    n = len(row) if upto is None else min(upto, len(row))
    out = []
    for gun in used(track):
        mine = [i for i in range(n) if row[i] == gun]
        avg = lambda q: (lambda v: sum(v) / len(v) if v else None)([g[i] for i in mine if kinds[i] == q])  # noqa: E731
        out.append({"gun": gun, "shots": len(mine), "split": avg("split"), "transition": avg("transition"),
                    "hits": hits(track, gun)})
    return out


# ------------------------------------------------------------------ silhouettes, pointing right, 30 high
def _box(a, b, c, d):
    return [(a, b), (c, b), (c, d), (a, d)]


WIDTH = {"pistol": 44, "rifle": 100, "shotgun": 104, "pcc": 78, "sniper": 116, "mini_rifle": 88}
_PARTS: Dict[str, Sequence] = {
    "pistol": [[(2, 3), (4, 2), (42, 2), (44, 4), (44, 11), (41, 12), (41, 15), (15, 15), (11, 30), (0, 30), (5, 14), (2, 11)]],
    "rifle": [[(0, 7), (18, 9), (18, 14), (12, 15), (8, 21), (0, 21)], _box(17, 9.5, 31, 13), _box(30, 8, 55, 16),
              [(33, 15), (39, 15), (36, 27), (29, 27)], [(43, 15), (51, 15), (55, 29), (47, 30)], _box(54, 7.5, 80, 14),
              _box(79, 9.5, 100, 12), _box(93, 8.5, 100, 13), _box(37, 1.5, 52, 6), _box(41, 5, 48, 9)],
    "shotgun": [[(0, 12), (24, 7), (33, 7), (33, 14), (27, 15), (5, 25), (0, 25)], _box(30, 6, 52, 15), _box(51, 6, 104, 9.5),
                _box(51, 10.5, 93, 14), _box(59, 9, 78, 16.5), _box(101, 4, 103, 7)],
    "pcc": [[(0, 7), (14, 9), (14, 14), (8, 19), (0, 19)], _box(13, 9.5, 25, 12.5), _box(24, 8, 47, 16),
            [(26, 15), (32, 15), (29, 27), (22, 27)], [(37, 15), (42.5, 15), (43.5, 30), (38, 30)], _box(46, 7.5, 64, 14),
            _box(63, 9.5, 78, 12), _box(31, 2, 38, 7), _box(31, 6, 38, 9)],
    "sniper": [[(0, 9), (22, 8), (70, 9), (76, 11), (76, 15), (40, 16), (34, 17), (29, 26), (22, 26), (24, 18), (14, 19), (6, 24),
                (0, 24)], _box(60, 9, 112, 11.5), _box(108, 7.5, 116, 13), _box(38, 2, 62, 5), _box(34, 1, 41, 6),
               _box(59, 0.5, 68, 6.5), _box(43, 4, 46, 9), _box(55, 4, 58, 9), _box(45, 15, 54, 21),
               [(72, 14), (75, 14), (70, 30), (67, 30)], [(73, 14), (76, 14), (82, 30), (79, 30)]],
    "mini_rifle": [[(0, 11), (20, 8), (60, 9), (62, 13), (38, 15.5), (32, 17), (28, 23), (22, 22), (22, 17), (6, 24), (0, 24)],
                   _box(30, 5, 50, 10), _box(49, 6.5, 88, 9), _box(85, 4, 87, 7), [(40, 14), (46, 14), (49, 26), (43, 27)]],
}
_GUARD = {"pistol": (14, 13, 11, 8), "rifle": (37, 14.5, 7, 6), "shotgun": (35, 13.5, 11, 7), "pcc": (30, 14.5, 8, 6),
          "mini_rifle": (31, 14, 9, 6)}


def width(shape: str, h: float) -> float:
    return WIDTH[shape] * h / 30


def outline(shape: str):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath, QPolygonF
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)
    for part in _PARTS[shape]:
        q = QPainterPath()
        q.addPolygon(QPolygonF([QPointF(*c) for c in part]))
        q.closeSubpath()
        out = out.united(q)
    if shape in _GUARD:                         # the trigger guard is a ring
        r, ring, hole = QRectF(*_GUARD[shape]), QPainterPath(), QPainterPath()
        ring.addRoundedRect(r, 3, 3)
        hole.addRoundedRect(r.adjusted(1.7, 1.7, -1.7, -1.7), 2, 2)
        out = out.united(ring.subtracted(hole))
    return out


_made: dict = {}


def draw(p, shape: str, x: float, y: float, h: float, color) -> float:
    """Draws it `h` high with its upper left corner there. Returns how wide it is."""
    from PySide6.QtCore import Qt
    if shape not in _made:
        _made[shape] = outline(shape)
    p.save()
    p.translate(x, y)
    p.scale(h / 30, h / 30)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(_made[shape])
    p.restore()
    return width(shape, h)


def icon(shape: str, color: str = "#d8dbe2"):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    pm = QPixmap(120, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    draw(p, shape, 1, 1, 30, QColor(color))
    p.end()
    return QIcon(pm)
