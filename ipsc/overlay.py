"""Overlay renderer shared by the live preview, the overlay editor and the video export.

Everything that's drawn comes from the project's Theme: colours, shape style, font, and a list of
freely placed elements (name plate, timer, shot timeline, splits, stats bar, metric tiles, text,
logos, sponsor spots, shapes, gap). Element positions are fractions of the shooter's area, and
sizes scale with the frame, so the small preview and the full-HD export look the same.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF, QRadialGradient)

from .i18n import N_, tr as _tr, video_language, vt as _vt
from . import applog, autofind, brand, follow, guns, scoring
from .models import (CAMERA_TOPDOWN, LAYOUT_GHOST, MODE_HUD, MODE_SBS, MODE_TOPDOWN, Project, Track,
                     camera_of)
from . import intro as intro_fx
from . import compare, retro, review, vertical
from .targets import draw_target, target_ratio, zone_legend
from .theme import COMPARE_KINDS, Element, Theme

FONT_DIR = Path(__file__).resolve().parent / "fonts"
_bundled_family: Optional[str] = None


# ---------------------------------------------------------------------------
# numpy <-> QImage
# ---------------------------------------------------------------------------
def bgr_to_qimage(frame: np.ndarray) -> QImage:
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return img.convertToFormat(QImage.Format_RGB32)


def qimage_to_rgb(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), np.uint8, count=img.bytesPerLine() * h).reshape(h, img.bytesPerLine())
    return arr[:, : w * 3].reshape(h, w, 3).copy()


def even(v: float) -> int:
    v = int(round(v))
    return v - (v % 2)


def bundled_family() -> str:
    global _bundled_family
    if _bundled_family is None:
        _bundled_family = "Arial Narrow"
        for f in sorted(FONT_DIR.glob("*.ttf")):
            fid = QFontDatabase.addApplicationFont(str(f))
            fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            if fams:
                _bundled_family = fams[0]
    return _bundled_family


# ---------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------
def text_w(f: QFont, s: str) -> float:
    return QFontMetricsF(f).horizontalAdvance(s)


def text_box_h(f: QFont) -> float:
    fm = QFontMetricsF(f)
    return fm.ascent() + fm.descent()


MIN_FIT = 0.52          # how far a font may be shrunk to fit before anything is cut


def fit_font(f: QFont, s: str, max_w: float, floor: float = MIN_FIT) -> QFont:
    """The same font, small enough that `s` fits in `max_w` - down to `floor` of its size.

    Shrinking beats cutting. A club name read as "S:T ESKIL..." tells you nothing and is
    wrong on screen for the club, where a couple of points smaller is barely noticeable.
    """
    if max_w is None or max_w <= 0:
        return f
    w = QFontMetricsF(f).horizontalAdvance(s)
    if w <= max_w or w <= 0:
        return f
    size = f.pointSizeF() if f.pointSizeF() > 0 else float(f.pixelSize())
    use_px = f.pointSizeF() <= 0
    want = max(size * floor, size * float(max_w) / float(w))
    g = QFont(f)
    for _ in range(8):                      # letter spacing is not linear in size, so close in
        if use_px:
            g.setPixelSize(max(1, int(round(want))))
        else:
            g.setPointSizeF(max(1.0, want))
        if QFontMetricsF(g).horizontalAdvance(s) <= max_w or want <= size * floor + 1e-6:
            break
        want = max(size * floor, want * 0.94)
    return g


def draw_text(p: QPainter, x: float, y: float, s: str, f: QFont, color: QColor, align=Qt.AlignLeft,
              max_w: Optional[float] = None, shrink: bool = False, elide: bool = True,
              floor: float = MIN_FIT) -> float:
    """y = top of the text box. Returns drawn width.

    With `shrink`, text too wide for `max_w` is made smaller rather than cut. With
    `elide=False` it is never cut at all - for text that means nothing abbreviated.
    """
    if max_w is not None and shrink:
        f = fit_font(f, s, max_w, floor)
    fm = QFontMetricsF(f)
    if max_w is not None and elide and fm.horizontalAdvance(s) > max_w:
        s = fm.elidedText(s, Qt.ElideRight, max_w)
    w = fm.horizontalAdvance(s)
    if align == Qt.AlignRight:
        x -= w
    elif align == Qt.AlignHCenter:
        x -= w / 2
    p.setFont(f)
    p.setPen(color)
    p.drawText(QPointF(x, y + fm.ascent()), s)
    return w


def lerp_color(a: QColor, b: QColor, k: float) -> QColor:
    k = max(0.0, min(1.0, k))
    return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k),
                  int(a.blue() + (b.blue() - a.blue()) * k), int(a.alpha() + (b.alpha() - a.alpha()) * k))


def with_alpha(c: QColor, a: int) -> QColor:
    c = QColor(c)
    c.setAlpha(max(0, min(255, int(a))))
    return c


# ---------------------------------------------------------------------------
# Style: the theme turned into colours, fonts and shapes
# ---------------------------------------------------------------------------
class Style:
    def __init__(self, theme: Theme, assets: Optional[dict] = None):
        self.t = theme
        self.assets = assets or {}
        self._img: Dict[str, QImage] = {}
        self.family = theme.font_family or bundled_family()

    def col(self, key: str) -> QColor:
        if key and key.startswith("#"):
            return QColor(key)
        return QColor(self.t.color(key))

    def shooter(self, i: int) -> QColor:
        return self.col("shooter1" if i % 2 == 0 else "shooter2")

    def font(self, px: float, w: str = "b", italic: Optional[bool] = None, spacing: float = 0.0) -> QFont:
        f = QFont(self.family)
        f.setPixelSize(max(6, int(px)))
        f.setWeight({"xb": QFont.ExtraBold, "b": QFont.Bold, "sb": QFont.DemiBold}.get(w, QFont.Bold))
        f.setItalic(self.t.italic if italic is None else italic)
        try:
            f.setFeature(QFont.Tag("tnum"), 1)
        except Exception:
            applog.quiet("a font setting couldn't be used")
        if spacing:
            f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return f

    def image(self, ref: str) -> Optional[QImage]:
        """ref = asset id."""
        if not ref or ref not in self.assets:
            return None
        if ref not in self._img:
            img = QImage.fromData(QByteArray(self.assets[ref].bytes()))
            self._img[ref] = img if not img.isNull() else None
        return self._img[ref]

    # -- shapes ---------------------------------------------------------------
    def path(self, x, y, w, h, c=None, style: Optional[str] = None) -> QPainterPath:
        style = style or self.t.shape
        c = (min(h * 0.32, w * 0.3) if c is None else c) * self.t.corner
        path = QPainterPath()
        if style == "rounded":
            path.addRoundedRect(QRectF(x, y, w, h), min(c, h / 2), min(c, h / 2))
        elif style == "pill":
            path.addRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
        elif style == "slanted":
            sk = min(c * 1.4, w * 0.3)
            path.addPolygon(QPolygonF([QPointF(x, y + h), QPointF(x + sk, y), QPointF(x + w, y),
                                       QPointF(x + w - sk, y + h)]))
            path.closeSubpath()
        elif style == "square":
            path.addRect(QRectF(x, y, w, h))
        else:  # clipped
            c = max(0.0, min(c, h * 0.45, w * 0.3))
            path.addPolygon(QPolygonF([QPointF(x + c, y), QPointF(x + w, y), QPointF(x + w, y + h - c),
                                       QPointF(x + w - c, y + h), QPointF(x, y + h), QPointF(x, y + c)]))
            path.closeSubpath()
        return path

    def fill(self, p: QPainter, x, y, w, h, color: QColor, c=None, style=None, border=None):
        path = self.path(x, y, w, h, c, style)
        p.fillPath(path, color)
        if border if border is not None else self.t.border:
            p.setPen(QPen(with_alpha(self.col("text"), 60), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

    def brackets(self, p: QPainter, r: QRectF, color: QColor, L: float, width: float, pad: float = 0.0):
        if not self.t.brackets:
            return
        x0, y0, x1, y1 = r.left() - pad, r.top() - pad, r.right() + pad, r.bottom() + pad
        p.setPen(QPen(color, width, Qt.SolidLine, Qt.SquareCap))
        for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * L, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * L))

    def stripes(self, p: QPainter, r: QRectF, color: QColor, step: float):
        if not self.t.hazard:
            return
        p.save()
        p.setClipRect(r)
        p.fillRect(r, color)
        p.setPen(Qt.NoPen)
        p.setBrush(self.col("ink"))
        x = r.left() - r.height()
        while x < r.right():
            p.drawPolygon(QPolygonF([QPointF(x, r.bottom()), QPointF(x + r.height(), r.top()),
                                     QPointF(x + r.height() + step / 2, r.top()), QPointF(x + step / 2, r.bottom())]))
            x += step
        p.restore()

    def tag(self, p: QPainter, x, y, h, txt, bg: QColor, fg: QColor, px, align=Qt.AlignLeft) -> float:
        f = self.font(px, "xb")
        w = text_w(f, txt) + h * 0.9
        if align == Qt.AlignRight:
            x -= w
        self.fill(p, x, y, w, h, bg, h * 0.35)
        draw_text(p, x + w / 2, y + (h - text_box_h(f)) / 2 + 0.5, txt, f, fg, Qt.AlignHCenter)
        return w

    def draw_image(self, p: QPainter, img: QImage, x, y, h, max_w=None, opacity=1.0) -> float:
        if img is None or img.isNull():
            return 0.0
        w = h * img.width() / max(1, img.height())
        if max_w and w > max_w:
            w = max_w
            h = w * img.height() / max(1, img.width())
        p.save()
        p.setOpacity(p.opacity() * opacity)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(x, y, w, h), img)
        p.restore()
        return w


# ---------------------------------------------------------------------------
# timing state
# ---------------------------------------------------------------------------
class HudState:
    def __init__(self, track: Track, tau: float):
        self.rel = track.rel_shots()
        end = track.final_time()
        self.final = self.rel[-1] if self.rel else (end if end > 0 else None)
        self.fired = [s for s in self.rel if s <= tau + 1e-9]
        if tau < 0 or track.beep_time is None:
            self.clock = 0.0
        elif self.final is not None and tau >= self.final:
            self.clock = self.final
        else:
            self.clock = tau
        self.finished = self.final is not None and tau >= self.final
        self.last = self.fired[-1] if self.fired else None
        self.splits = [b - a for a, b in zip([0.0] + self.fired[:-1], self.fired)]  # first = draw
        self.split = self.splits[-1] if self.splits else None
        self.all_splits = [b - a for a, b in zip([0.0] + self.rel[:-1], self.rel)]
        body = self.all_splits[1:]
        self.median = median(body) if body else None
        self.tau = tau


def before_shots(track) -> Dict[int, str]:
    """What the user has said came before a shot, "G" where another weapon was taken up, and "F" where
    they moved to a new position ("RF" and "GF" when a reload or a change of weapon was made on the way)."""
    out = review.before(track)
    for q in review.places(track)[1:]:
        kind = out.get(q.first, "-")
        if kind in ("R", "G", "-"):
            out[q.first] = "F" if kind == "-" else kind + "F"
    return out


def split_color(sty: Style, i: int, value: float, med: Optional[float], said: str = "") -> QColor:
    """By how long it was, unless the user has said what it was."""
    if i == 0:
        return sty.col("draw")
    if said == "F":
        return sty.col("move")
    if said in ("G", "GF"):
        return sty.col("gun")
    if said in ("R", "RF"):
        return sty.col("reload")
    if said in ("T", "J"):
        return sty.col("transition")
    if not med:
        return sty.col("normal")
    r = value / med
    if r < 0.85:
        return sty.col("fast")
    if r < 1.2:
        return sty.col("normal")
    if r < 2.2 or said == "S":
        return sty.col("slow")
    return sty.col("transition")


def pulse_k(st: HudState, pulse_ms: int) -> float:
    if st.last is None:
        return 0.0
    age = (st.tau - st.last) * 1000
    if 0 <= age < pulse_ms:
        ph = age / max(1, pulse_ms)
        return 1 - ph * ph
    return 0.0


def scale_for(rect: QRectF) -> float:
    """How big the furniture is drawn, as a fraction of its reference size.

    Strictly proportional to the picture. The floor only exists to keep a degenerate region
    from producing zero-sized fonts; it used to sit at 0.3, which meant that below that size
    the overlay stopped shrinking and quietly ate more and more of the frame - so a preview
    composed small showed a heavier overlay than the export it was previewing.
    """
    return max(0.08, min(rect.width() / 1280.0, rect.height() / 1080.0))


@dataclass
class EndState:
    """How far the result screen has come, for the pieces that move by themselves."""
    holes: Optional[float] = None
    win: bool = False
    win_anim: Optional[float] = None
    footer: str = ""
    footer_color: Optional[QColor] = None


class RC:
    """Everything an element needs to draw itself."""

    def __init__(self, sty: Style, track: Track, idx: int, tau: float, sport: str, stage: str, pulse_ms: int,
                 region: QRectF, tracks: Sequence[Track] = (), min_shots: int = 0,
                 dmr_limit: float = 0.0, dmr_factor: float = 1.0,
                 match_name: str = "", stage_no: str = ""):
        self.sty, self.track, self.idx, self.tau = sty, track, idx, tau
        self.st = HudState(track, tau)
        self.sport, self.stage, self.pulse_ms, self.region = sport, stage, pulse_ms, region
        self.color = sty.shooter(idx)
        self.ctx = scoring.Ctx(track, self.st, sport, stage, int(min_shots or 0),
                              float(dmr_limit or 0.0), float(dmr_factor or 1.0))
        self.tracks = list(tracks)
        self.match_name, self.stage_no = match_name or "", stage_no or ""
        self.intro = ("none", 1.0)        # (effect, 0..1 progress) for the elements along the top
        self.cmp = None                   # the two shooters compared (compare.py), when there are two
        self.gap: Optional[QRectF] = None  # side by side: where the gap box stands, to keep clear of it
        self.end = EndState()             # the result screen: what moves by itself there
        self.split_anim = ("none", 1.0)   # ditto for a split that has just joined the list

    def value(self, key: str) -> str:
        return scoring.value(key, self.ctx)


# ---------------------------------------------------------------------------
# elements: each returns its (w, h); draws when x/y are given
# ---------------------------------------------------------------------------
def _logo_ref(rc: RC, src: str) -> str:
    sh = rc.track.shooter
    if src == "shooter_logo":
        return sh.logo_id
    if src == "club_logo":
        return sh.club_logo_id
    if src and src.startswith("asset:"):
        return src[6:]
    return ""


ESKILS_BLUE = QColor(9, 48, 82)          # the club's deep sea blue
WORDMARK_SCALE = 0.85                    # the club's lettering, against the line it replaces


def el_name_plate(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, sh, pr = rc.sty, rc.track.shooter, el.params
    # A little shallower than it was: the plate was taller than the text inside it needed,
    # and that height is spent at the top of every frame.
    H = 70 * s
    tag_h = H - 22 * s
    name = sh.name().upper()
    fname = sty.font(42 * s, "xb")
    show_club = pr.get("show_club", True) and bool(sh.club)

    # S:t Eskils Skyttar supplied their own lettering and their gripen, so a shooter entered
    # under that club gets both instead of the plain club line.
    eskils = show_club and brand.is_eskils(sh.club)
    # Two places it can go: in the name frame beside the shooter, where it needs its dark
    # edge to read against the gold, or out on the dark panel after the club's own
    # lettering, where plain white is cleaner.
    where = str(pr.get("gripen", "frame")).lower()
    in_frame = eskils and where != "club"
    # On the club's own deep blue the gripen reads in plain white; the dark rim it needs
    # against gold would only muddy it here.
    grip = brand.gripen(int(max(8, tag_h * 0.74)), outline=False) if in_frame else None
    grip_w = (grip.width() + 16 * s) if grip is not None else 0.0

    name_w = text_w(fname, name) + tag_h * 0.9
    tag_w = name_w + grip_w
    logo = sty.image(_logo_ref(rc, pr.get("logo", "")))
    logo_w = (tag_h * logo.width() / max(1, logo.height()) + 10 * s) if logo else 0
    lines = []
    if pr.get("show_division", True) and sh.discipline:
        lines.append((sh.discipline.upper(), sty.font(25 * s, "b", spacing=0.8 * s),
                      sty.col("text"), None, None))
    if show_club:
        clogo = sty.image(sh.club_logo_id) if pr.get("club_logo", True) else None
        fclub = sty.font(20 * s, "sb", spacing=0.8 * s)
        # A touch smaller than the line of text it stands in for: the lettering is all
        # capitals and sits tall, so matching the text height makes it look oversized.
        mark = (brand.wordmark(int(max(6, text_box_h(fclub) * WORDMARK_SCALE)), sty.col("label"))
                if eskils else None)
        lines.append((sh.club.upper(), fclub, sty.col("label"),
                      None if mark is not None else clogo, mark))
    club_grip = (brand.gripen(int(max(8, text_box_h(sty.font(20 * s, "sb")) * 1.7)), outline=False)
                 if (eskils and not in_frame) else None)
    info_w = 0.0
    for txt, f, _c, im, mark in lines:
        wline = (mark.width() if mark is not None else text_w(f, txt)) + (22 * s if im else 0)
        if mark is not None and club_grip is not None:
            wline += club_grip.width() + 12 * s
        info_w = max(info_w, wline)
    w = 12 * s + logo_w + tag_w + (16 * s + info_w if lines else 0) + 16 * s
    if x is None:
        return w, H
    if pr.get("background", True):
        sty.fill(p, x, y, w, H, sty.col("panel"))
        p.fillRect(QRectF(x, y + H - 4 * s, w * 0.6, 4 * s), rc.color)
    cx = x + 12 * s
    if logo:
        cx += sty.draw_image(p, logo, cx, y + 10 * s, tag_h) + 10 * s
    if eskils:
        # The club's own colours: deep sea blue inside, the frame's gold kept as the edge,
        # and the name in white.
        tag_r = QRectF(cx, y + 10 * s, tag_w, tag_h)
        path = sty.path(tag_r.x(), tag_r.y(), tag_r.width(), tag_r.height(), tag_h * 0.35, None)
        p.fillPath(path, ESKILS_BLUE)
        p.setPen(QPen(rc.color, max(1.5, 2.4 * s)))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        name_col = QColor(255, 255, 255)
    else:
        sty.fill(p, cx, y + 10 * s, tag_w, tag_h, rc.color, tag_h * 0.35)
        name_col = sty.col("ink")
    # the name keeps the middle of its own part of the frame; the gripen takes the right
    draw_text(p, cx + name_w / 2, y + 10 * s + (tag_h - text_box_h(fname)) / 2, name, fname,
              name_col, Qt.AlignHCenter)
    if grip is not None:
        sty.draw_image(p, grip, cx + name_w + 2 * s,
                       y + 10 * s + (tag_h - grip.height()) / 2, grip.height())
    ix = cx + tag_w + 16 * s
    ly = y + 11 * s
    for txt, f, col, im, mark in lines:
        tx = ix
        if im:
            tx += sty.draw_image(p, im, ix, ly + 2 * s, text_box_h(f) - 4 * s) + 6 * s
        if mark is not None:
            # sat on the middle of the line it replaces, not its top, now that it is shorter
            mw = sty.draw_image(p, mark, tx, ly + (text_box_h(f) - mark.height()) / 2, mark.height())
            if club_grip is not None:
                sty.draw_image(p, club_grip, tx + mw + 12 * s,
                               ly + (mark.height() - club_grip.height()) / 2, club_grip.height())
        else:
            draw_text(p, tx, ly, txt, f, col)
        ly += 30 * s
    return w, H


def el_match_name(p, rc: RC, el: Element, s: float, x=None, y=None):
    """The match this stage belongs to. Its own object, so it can be placed anywhere."""
    sty, pr = rc.sty, el.params
    txt = (rc.match_name or pr.get("fallback", "")).upper()
    f = sty.font(pr.get("size", 26) * s, "b", spacing=1.6 * s)
    lab = _vt(pr.get("label", ""))
    fl = sty.font(15 * s, "sb", spacing=1.6 * s)
    pad = 14 * s
    w = max(text_w(f, txt), text_w(fl, lab)) + pad * 2
    h = (text_box_h(fl) + 4 * s if lab else 0) + text_box_h(f) + 16 * s
    if x is None or not txt:
        return (w, h) if txt else (0.0, 0.0)
    if pr.get("background", True):
        sty.fill(p, x, y, w, h, sty.col("panel"), 8 * s)
        p.fillRect(QRectF(x, y + 6 * s, 4 * s, h - 12 * s), rc.color)
    ty = y + 8 * s
    if lab:
        draw_text(p, x + pad, ty, lab, fl, sty.col("label"))
        ty += text_box_h(fl) + 4 * s
    draw_text(p, x + pad, ty, txt, f, sty.col("text"))
    return w, h


_STAGE_LEAD = re.compile(r"^\s*(?:stage|bana)?\s*(\d+)\s*[.:)\-\u2013\u2014]?\s+", re.I)


def _stage_title(name: str, num: str) -> str:
    """The stage's name without its number, when the number has a tab of its own.

    Stages get written down as "Stage 3 - Jingle all the steel" as often as not, and drawing
    that beside a tab reading STAGE 3 says it twice. The number only comes off when it is the
    number already being shown, so "Stage 12" sitting in stage 3's name stays put - that is
    someone's actual title, not a repeat.
    """
    s = " ".join((name or "").split())
    m = _STAGE_LEAD.match(s)
    if m and num and m.group(1).lstrip("0") == num.strip().lstrip("0"):
        return s[m.end():].strip(" -\u2013\u2014:") or s
    return s


def el_stage_name(p, rc: RC, el: Element, s: float, x=None, y=None):
    """The stage: its number in a tab, its name beside it."""
    sty, pr = rc.sty, el.params
    num = (rc.stage_no or "").strip()
    name = _stage_title(rc.stage, num).upper()
    if not num and not name:
        return (0.0, 0.0) if x is None else (0.0, 0.0)
    fn = sty.font(pr.get("size", 26) * s, "xb", spacing=0.6 * s)
    ft = sty.font(pr.get("size", 26) * s * 0.92, "xb", spacing=1.0 * s)
    pad = 14 * s
    h = text_box_h(fn) + 16 * s
    tab_w = (text_w(ft, _vt("STAGE {0}", num)) + 20 * s) if num else 0.0
    w = pad + tab_w + (10 * s + text_w(fn, name) if name else 0) + pad
    if x is None:
        return w, h
    if pr.get("background", True):
        sty.fill(p, x, y, w, h, sty.col("panel"), 8 * s)
    cx = x + pad
    if num:
        sty.fill(p, cx, y + 5 * s, tab_w, h - 10 * s, rc.color, (h - 10 * s) * 0.3)
        draw_text(p, cx + tab_w / 2, y + 5 * s + ((h - 10 * s) - text_box_h(ft)) / 2,
                  _vt("STAGE {0}", num), ft, sty.col("ink"), Qt.AlignHCenter)
        cx += tab_w + 10 * s
    if name:
        draw_text(p, cx, y + 8 * s, name, fn, sty.col("text"))
    return w, h


def el_placement(p, rc: RC, el: Element, s: float, x=None, y=None):
    """Where they came on this stage: their division large, combined small beneath.

    Only drawn when the placings are known, which means they were fetched from Shoot'n
    Score It - there is nowhere else they could come from, and an empty box on every other
    stage would be worse than no box.
    """
    sty, sh, pr = rc.sty, rc.track.shooter, el.params
    place = int(getattr(sh, "stage_place", 0) or 0)
    comb = int(getattr(sh, "combined_place", 0) or 0)
    if not place and not comb:
        return 0.0, 0.0
    of = int(getattr(sh, "stage_place_of", 0) or 0)
    comb_of = int(getattr(sh, "combined_place_of", 0) or 0)
    div = (sh.discipline or _vt("DIVISION")).upper()
    big = f"{_ordinal(place)}" if place else "–"
    sub = _vt("{0} COMBINED", _ordinal(comb)) if comb else ""
    if comb and comb_of:
        sub += _vt(" OF {0}", comb_of)
    fl = sty.font(15 * s, "sb", spacing=1.4 * s)
    fb = sty.font(pr.get("size", 54) * s, "xb")
    fs = sty.font(18 * s, "b", spacing=0.8 * s)
    label = div + (_vt(" · OF {0}", of) if of else "")
    pad = 18 * s
    w = max(text_w(fl, label), text_w(fb, big) + (10 * s), text_w(fs, sub)) + pad * 2
    h = text_box_h(fl) + 6 * s + text_box_h(fb) + (4 * s + text_box_h(fs) if sub else 0) + 18 * s
    if x is None:
        return w, h
    if pr.get("background", True):
        sty.fill(p, x, y, w, h, sty.col("panel"), 10 * s)
        p.fillRect(QRectF(x + 10 * s, y + 12 * s, 5 * s, h - 24 * s), rc.color)
    ty = y + 9 * s
    draw_text(p, x + pad, ty, label, fl, sty.col("label"))
    ty += text_box_h(fl) + 6 * s
    draw_text(p, x + pad, ty, big, fb, rc.color)
    ty += text_box_h(fb) + 4 * s
    if sub:
        draw_text(p, x + pad, ty, sub, fs, sty.col("text"))
    return w, h


def _ordinal(n: int) -> str:
    """1st, 2nd, 3rd, 4th - including the teens, which do not follow the rule."""
    if n <= 0:
        return "–"
    how = {"sv": ":A" if n % 10 in (1, 2) and n % 100 not in (11, 12) else ":E", "de": ".", "it": "°",
           "fr": "ER" if n == 1 else "E", "es": ".º"}.get(video_language())
    if how:
        return f"{n}{how}"
    if 11 <= (n % 100) <= 13:
        return f"{n}TH"
    return f"{n}{ {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH') }"


def el_clock(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, st, pr = rc.sty, rc.st, el.params
    d = int(pr.get("decimals", 3))
    fc = sty.font(66 * s, "xb")
    cw = text_w(fc, "88." + "8" * d)
    lab_w = 110 * s
    w, H = cw + lab_w + 30 * s, 78 * s
    if x is None:
        return w, H
    if pr.get("background", True):
        sty.fill(p, x, y, w, H, sty.col("panel"))
    fin = st.finished
    ccol = sty.col("final") if fin else sty.col("text")
    right = x + w - 14 * s
    draw_text(p, right, y + (H - 4 * s - text_box_h(fc)) / 2, f"{st.clock:.{d}f}", fc, ccol, Qt.AlignRight)
    lx = right - cw - 14 * s
    draw_text(p, lx, y + 14 * s, _vt(pr.get("label", "RUN TIME")), sty.font(17 * s, "sb", spacing=1.3 * s),
              sty.col("label"), Qt.AlignRight)
    if pr.get("status", True):
        if st.tau < 0 or st.final is None:
            stt, sc = _vt("READY"), sty.col("label")
        elif fin:
            stt, sc = _vt("FINAL"), sty.col("final")
        else:
            stt, sc = _vt("LIVE"), sty.col("shot")
        draw_text(p, lx, y + 36 * s, stt, sty.font(19 * s, "xb", spacing=1.3 * s), sc, Qt.AlignRight)
    return w, H


GUN_STRIP = 27              # what the weapons add to the timeline's height


def _gun_strip(p, rc: RC, x0, x1, y, s, tx):
    """A section for each weapon, from its first shot to the first one with another."""
    sty, st = rc.sty, rc.st
    h, f = 22 * s, sty.font(17 * s, "sb")
    row = guns.of_shots(rc.track)
    begin = [0] + [i for i in guns.changes(rc.track) if i < len(st.fired)]
    if not row[0]:                              # not said from the start: from where it was
        begin = [i for i in range(len(row)) if row[i]][:1] + begin[1:]
        begin = [i for i in begin if i < len(st.fired)]
    for k, i in enumerate(begin):
        last = k + 1 == len(begin)
        a = x0 if i == 0 else tx(st.fired[i])
        b = tx(st.clock) if last else tx(st.fired[begin[k + 1]]) - 2 * s
        g = row[i]
        name = guns.title(g, _vt).upper()
        gh = 14 * s
        iw, tw = guns.width(g[0], gh), text_w(f, name)
        room = (x1 if last else b) - a          # nothing comes after the one in use, so it may be wider than its time
        full, small = iw + tw + 21 * s, iw + 12 * s
        if room < small:
            full = small = 0
        elif room < full:
            full = small
        b = max(b, a + full) if last else b
        if b - a < 1:
            continue
        sty.fill(p, a, y, b - a, h, sty.col("panel"), 0)
        p.fillRect(QRectF(a, y, 3 * s, h), rc.color)
        if full:
            guns.draw(p, g[0], a + 8 * s, y + (h - gh) / 2, gh, sty.col("text"))
        if full > small:
            draw_text(p, a + 15 * s + iw, y + (h - text_box_h(f)) / 2, name, f, sty.col("text"))


def el_shot_timeline(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, st, pr = rc.sty, rc.st, el.params
    w = pr.get("w", 0.972) * rc.region.width() * el.scale / max(el.scale, 1e-6)
    h = 28 * s
    strip = pr.get("guns", True) and rc.track.guns and guns.used(rc.track)
    all_h = h + (GUN_STRIP * s if strip else 0)
    if x is None:
        return w, all_h
    sty.fill(p, x, y, w, h, sty.col("panel"), h * 0.5)
    cap = _vt(pr.get("caption", "SHOTS"))
    if pr.get("caption_name"):
        cap = rc.track.shooter.name().upper()
    fcap = sty.font(h * 0.62, "xb")
    x0 = x + h * 0.7
    if cap:
        cw = max(pr.get("cap_w", 0) * s, text_w(fcap, cap) + h * 1.4)
        sty.fill(p, x, y, cw, h, rc.color, h * 0.5)
        draw_text(p, x + cw / 2, y + (h - text_box_h(fcap)) / 2, cap, fcap, sty.col("ink"), Qt.AlignHCenter)
        x0 = x + cw + 6 * s
    x1 = x + w - h * 0.7
    span = max(st.final or 0.0, st.clock, 1.0) * 1.02

    def tx(v):
        return x0 + (x1 - x0) * max(0.0, min(1.0, v / span))
    bh, by = h * 0.42, y + h * 0.29
    p.fillRect(QRectF(x0, by, x1 - x0, bh), QColor(255, 255, 255, 22))
    start = st.fired[-1] if st.fired else 0.0
    if st.tau > 0 and not st.finished:
        p.fillRect(QRectF(tx(start), by, max(0.0, tx(st.clock) - tx(start)), bh), with_alpha(rc.color, 150))
    prev, said = 0.0, before_shots(rc.track)
    for i, (shot, sp) in enumerate(zip(st.fired, st.splits)):
        p.fillRect(QRectF(tx(prev), by, max(1.0, tx(shot) - tx(prev) - 1.5 * s), bh),
                   sty.col("move") if said.get(i) in ("RF", "GF") else split_color(sty, i, sp, st.median, said.get(i, "")))
        if said.get(i) in ("RF", "GF"):         # done on the move: both can be seen
            q = (tx(shot) - tx(prev)) / 3
            p.fillRect(QRectF(tx(prev) + q, by, q, bh), sty.col("reload" if said[i] == "RF" else "gun"))
        prev = shot
    p.setPen(QPen(QColor(255, 255, 255, 70), max(1.0, 1.2 * s)))
    sec = 1
    while sec < span:
        p.drawLine(QPointF(tx(sec), y + h * 0.12), QPointF(tx(sec), y + h * 0.26))
        sec += 1
    k = pulse_k(st, rc.pulse_ms)
    for i, shot in enumerate(st.fired):
        kk = k if i == len(st.fired) - 1 else 0.0
        ext = h * (0.66 + 0.5 * kk)
        p.setPen(QPen(lerp_color(sty.col("text"), sty.col("shot"), kk), max(1.5, (2.4 + 2 * kk) * s),
                      Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(tx(shot), y + h / 2 - ext / 2), QPointF(tx(shot), y + h / 2 + ext / 2))
    if pr.get("reloads", True):             # a letter in the pause a reload took
        fr = sty.font(h * 0.5, "xb", italic=False)
        for i, what in before_shots(rc.track).items():
            if what in ("R", "RF", "J") and i < len(st.fired):
                mid = (tx(st.fired[i - 1]) + tx(st.fired[i])) / 2
                draw_text(p, mid, y + (h - text_box_h(fr)) / 2, "!" if what == "J" else "R", fr, sty.col("ink"), Qt.AlignHCenter)
    if st.tau >= 0:
        px_ = tx(st.clock)
        p.setPen(Qt.NoPen)
        p.setBrush(sty.col("final") if st.finished else rc.color)
        p.drawPolygon(QPolygonF([QPointF(px_ - 6 * s, y - 7 * s), QPointF(px_ + 6 * s, y - 7 * s),
                                 QPointF(px_, y + 1 * s)]))
        if strip:
            _gun_strip(p, rc, x0, x1, y + h + 5 * s, s, tx)
    return w, all_h


def el_guns(p, rc: RC, el: Element, s: float, x=None, y=None):
    """What was done with each weapon. The hits belong to the finished run, so they come after the last shot."""
    sty, st, pr = rc.sty, rc.st, el.params
    all_ = guns.used(rc.track) if rc.track.guns else []
    if not all_:
        return 0, 0
    fi, fv = sty.font(16 * s, "sb"), sty.font(24 * s, "xb")
    names = [guns.title(g, _vt).upper() for g in all_]
    pic = max(guns.width(g[0], 20 * s) for g in all_)
    cols = [("shots", _vt("SHOTS"), 66 * s)] if pr.get("shots", True) else []
    cols += [("split", _vt("AVG SPLIT"), 92 * s)] if pr.get("split", True) else []
    cols += [(k, k, 40 * s) for k in "ACDM"] if pr.get("hits", True) else []
    cols = [(k, t, max(cw, text_w(fi, t) + 16 * s)) for k, t, cw in cols]
    first = 12 * s + pic + 10 * s + max(text_w(fi, n) for n in names) + 10 * s
    w, rh = first + sum(c[2] for c in cols) + 6 * s, 34 * s
    h = 34 * s + 24 * s + rh * len(all_) + 6 * s
    if x is None:
        return w, h
    sty.tag(p, x, y, 28 * s, _vt(pr.get("label", N_("WEAPONS"))), rc.color, sty.col("ink"), 19 * s)
    y2 = y + 34 * s
    sty.fill(p, x, y2, w, h - 34 * s, sty.col("panel"), 8 * s)
    sty.brackets(p, QRectF(x, y2, w, h - 34 * s), rc.color, 10 * s, 2 * s, 3 * s)
    at = x + first
    for _, t, cw in cols:
        draw_text(p, at + cw / 2, y2 + 5 * s, t, fi, sty.col("label"), Qt.AlignHCenter)
        at += cw
    for r, q in enumerate(guns.facts(rc.track, len(st.fired))):
        yy = y2 + 24 * s + r * rh
        ink = sty.col("text") if q["shots"] else with_alpha(sty.col("text"), 90)
        guns.draw(p, q["gun"][0], x + 12 * s, yy + (rh - 20 * s) / 2, 20 * s, ink)
        draw_text(p, x + 22 * s + pic, yy + (rh - text_box_h(fi)) / 2, names[r], fi, ink)
        at = x + first
        for k, _, cw in cols:
            v = str(q["shots"]) if k == "shots" else (f"{q['split']:.2f}" if q["split"] is not None else "–") if k == "split" \
                else str(q["hits"][k]) if q["hits"] and st.finished else "–"
            draw_text(p, at + cw / 2, yy + (rh - text_box_h(fv)) / 2, v, fv, ink, Qt.AlignHCenter)
            at += cw
    return w, h


def el_splits_list(p, rc: RC, el: Element, s: float, x=None, y=None):
    """The splits, in a panel that stays put.

    The panel used to be sized by how many splits had been fired, and drew nothing at all
    until the first one arrived - so it appeared from nowhere partway through the run and
    changed height at every shot, shoving whatever sat below it down the frame. It now holds
    one fixed place from the first frame to the last, and the splits animate into it.
    """
    sty, st = rc.sty, rc.st
    rows = max(1, int(el.params.get("rows", 10)))
    rh, w = 31 * s, 156 * s
    body_h = rh * rows + 10 * s
    h = 34 * s + body_h
    if x is None:
        return w, h

    items = list(enumerate(st.splits))[::-1][:rows]
    said = before_shots(rc.track)
    sty.tag(p, x, y, 28 * s, _vt("SPLITS"), rc.color, sty.col("ink"), 19 * s)
    y2 = y + 34 * s
    sty.fill(p, x, y2, w, body_h, sty.col("panel"), 8 * s)
    sty.brackets(p, QRectF(x, y2, w, body_h), rc.color, 10 * s, 2 * s, 3 * s)

    # the rows still to come, so the panel reads as a list waiting to fill rather than a
    # box that happens to be empty
    for r in range(len(items), rows):
        yy = y2 + 5 * s + r * rh
        p.fillRect(QRectF(x + 12 * s, yy + rh / 2 - 1 * s, w - 46 * s, 2 * s),
                   with_alpha(sty.col("label"), 26))

    # "animate splits" now means the row that just landed animates - it used to replay the
    # intro slide over the whole panel, which moved the box on every shot
    # k is how far through the landing animation the newest row is: 1.0 the instant a split
    # arrives, decaying to 0. With the animation switched off there is no landing to be part
    # way through, so it is 0 - pinning it to 1.0 leaves the panel permanently mid-animation,
    # with a red bar across the top row, that row slid half a row down over the one below it
    # and dimmed to a third.
    k = pulse_k(st, rc.pulse_ms) if rc.split_anim[0] != "none" else 0.0
    fi, fv = sty.font(18 * s, "sb"), sty.font(25 * s, "xb")
    for r, (i, sp) in enumerate(items):
        yy = y2 + 5 * s + r * rh
        fade = 1.0
        if r == 0 and k > 0:
            # The newest row brightens as it lands, and that is all it does.
            #
            # It used to slide half a row and dim to a third behind a solid red band at 140
            # alpha. In the preview you rarely saw it - scrubbing drops most frames and the
            # pulse is a couple of hundred milliseconds - but an export renders every frame,
            # so each split put a red slab over the top row for six or seven frames with its
            # own number half hidden behind and below it. The split you most want to read is
            # the one that has just landed, and it was the one you could not read.
            fade = 0.55 + 0.45 * (1.0 - k)
        a = int(255 * fade)
        draw_text(p, x + 12 * s, yy + 5 * s, f"{i + 1}", fi, with_alpha(sty.col("label"), a))
        c = split_color(sty, i, sp, st.median, said.get(i, ""))
        draw_text(p, x + w - 34 * s, yy + 2 * s, f"{sp:.2f}", fv, with_alpha(c, a), Qt.AlignRight)
        p.fillRect(QRectF(x + w - 26 * s, yy + 6 * s, 6 * s, rh - 12 * s), with_alpha(c, a))
    return w, h


BAR_H = 126.0            # the height the stats bar's insides were drawn for


def _slot(p, rc: RC, key: str, x, y, w, h, s, pulse: bool):
    """One cell of the stats bar.

    Everything vertical is measured against the cell's own height rather than a fixed 126,
    so the bar can be made shorter to free a strip for the match and stage without its
    contents spilling out of the bottom of it.
    """
    sty, st = rc.sty, rc.st
    v = s * (h / (BAR_H * s)) if s > 0 else s        # vertical unit: shrinks with the bar
    fl = sty.font(17 * v, "sb", spacing=1.4 * s)
    label = _vt(scoring.label(key))
    if key == "split" and len(st.fired) == 1:
        label = _vt("DRAW")
    draw_text(p, x, y + 14 * v, label, fl, sty.col("label"), max_w=w - 10 * s)
    k = pulse_k(st, rc.pulse_ms) if pulse else 0.0
    fv = sty.font(74 * v, "xb")
    ty = y + 36 * v
    val = rc.value(key)
    if key in ("shots", "shots_of_total"):
        num = str(len(st.fired))
        fv2 = sty.font(62 * v, "xb")
        boxw = max(88 * v, text_w(fv2, num) + 40 * s)
        kk = pulse_k(st, rc.pulse_ms)
        sty.fill(p, x, y + 44 * v, boxw, 66 * v, sty.col("shot") if kk > 0 else sty.col("text"), 12 * v)
        draw_text(p, x + boxw / 2, y + 44 * v + (66 * v - text_box_h(fv2)) / 2, num, fv2,
                  sty.col("text") if kk > 0 else sty.col("ink"), Qt.AlignHCenter)
        if key == "shots_of_total" and st.rel:
            draw_text(p, x + boxw + 10 * s, y + 76 * v, f"/ {len(st.rel)}", sty.font(24 * v, "b"),
                      sty.col("label"))
        return
    color = sty.col("text")
    if key == "split" and st.split is not None:
        color = split_color(sty, len(st.fired) - 1, st.split, st.median,
                            before_shots(rc.track).get(len(st.fired) - 1, ""))
    if val in ("-", ""):
        color = with_alpha(sty.col("text"), 90)
    while text_w(fv, val) * (1.3 if pulse else 1.0) > w - 20 * s and fv.pixelSize() > 12:
        fv.setPixelSize(fv.pixelSize() - 2)
    fm = QFontMetricsF(fv)
    p.save()
    p.translate(x, ty + fm.height() / 2)
    sc = 1 + 0.3 * k
    p.scale(sc, sc)
    vw = draw_text(p, 0, -fm.height() / 2, val, fv, lerp_color(color, sty.col("shot"), k))
    p.restore()
    if key == "split" and len(st.splits) >= 3:
        d = st.split - st.splits[-2]
        arrow, word, dc = ("▼", _vt("QUICKER"), sty.col("fast")) if d < 0 else ("▲", _vt("SLOWER"), sty.col("shot"))
        draw_text(p, x + vw + 10 * s, ty + 14 * v, f"{arrow}{abs(d):.2f}", sty.font(24 * v, "xb"), dc)
        draw_text(p, x + vw + 10 * s, ty + 42 * v, word, sty.font(15 * v, "sb", spacing=1.2 * s), dc)
    else:
        unit = scoring.METRICS.get(key).unit if key in scoring.METRICS else ""
        if unit and val not in ("-", ""):
            draw_text(p, x + vw * sc + 6 * s, ty + fm.ascent() - 26 * v, unit, sty.font(24 * v, "sb"),
                      sty.col("label"))


def el_stats_bar(p, rc: RC, el: Element, s: float, x=None, y=None):
    """The bar along the bottom. Its height is a parameter so a layout can free a strip
    above it for the match and the stage without the whole thing growing taller."""
    sty = rc.sty
    slots = el.params.get("slots", ["shots_of_total", "shot_time", "split"]) or ["shot_time"]
    # Narrower than it was: the match, the stage and the placing live out on either side of
    # it now, and the bar only needs the room its three numbers actually use.
    w = min(rc.region.width() - 36 * s, float(el.params.get("slot_w", 250)) * s * len(slots))
    h = float(el.params.get("height", BAR_H)) * s
    if x is None:
        return w, h
    sty.fill(p, x, y, w, h, sty.col("panel"), 22 * s)
    p.fillRect(QRectF(x + 20 * s, y, w - 20 * s, 4 * s), rc.color)
    sty.brackets(p, QRectF(x, y, w, h), rc.color, 16 * s, 3 * s, 5 * s)
    cw = (w - 22 * s) / len(slots)
    for i, key in enumerate(slots):
        cx = x + 22 * s + cw * i
        if i:
            p.setPen(QPen(QColor(255, 255, 255, 50), max(1.0, 2 * s)))
            p.drawLine(QPointF(cx - 8 * s, y + 18 * s), QPointF(cx - 8 * s, y + h - 16 * s))
        _slot(p, rc, key, cx + 6 * s, y, cw - 14 * s, h, s, key == el.params.get("pulse", "shot_time"))
    return w, h


def el_metric(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, pr = rc.sty, el.params
    key = pr.get("metric", "hit_factor")
    lab = _vt(pr.get("label") or scoring.label(key))
    show = not pr.get("final_only", not scoring.METRICS.get(key, scoring.METRICS["run_time"]).live) \
        or rc.st.finished
    val = rc.value(key) if show else "–"
    fl = sty.font(17 * s, "sb", spacing=1.3 * s)
    fv = sty.font(pr.get("size", 54) * s, "xb")
    w = max(text_w(fl, lab), text_w(fv, "8888.8888" if key == "hit_factor" else max(val, "88.88", key=len))) + 44 * s
    h = 28 * s + text_box_h(fv) + 10 * s
    if x is None:
        return w, h
    accent = rc.color if pr.get("accent", "shooter") == "shooter" else sty.col(pr.get("accent"))
    sty.fill(p, x, y, w, h, sty.col("panel"))
    p.fillRect(QRectF(x + 10 * s, y + 12 * s, 5 * s, h - 24 * s), accent)
    draw_text(p, x + 26 * s, y + 10 * s, lab, fl, sty.col("label"))
    draw_text(p, x + 26 * s, y + 30 * s, val, fv, sty.col("text"), max_w=w - 32 * s)
    return w, h


def el_text(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, pr = rc.sty, el.params
    txt = scoring.fill_placeholders(pr.get("text", "{name}"), rc.ctx)
    f = sty.font(pr.get("size", 28) * s, "xb" if pr.get("bold", True) else "sb", spacing=pr.get("spacing", 1) * s)
    pad = 12 * s if pr.get("background", False) else 0
    w, h = text_w(f, txt) + 2 * pad, text_box_h(f) + pad
    if x is None:
        return w, h
    if pr.get("background", False):
        bg = rc.color if pr.get("bg", "panel") == "shooter" else sty.col(pr.get("bg", "panel"))
        sty.fill(p, x, y, w, h, bg)
    col = rc.color if pr.get("color", "text") == "shooter" else sty.col(pr.get("color", "text"))
    draw_text(p, x + pad, y + pad / 2, txt, f, col)
    return w, h


def el_logo(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, pr = rc.sty, el.params
    img = sty.image(_logo_ref(rc, pr.get("source", "shooter_logo")))
    h = pr.get("height", 90) * s
    w = h * img.width() / max(1, img.height()) if img else h
    if x is None:
        return w, h
    if img:
        if pr.get("background", False):
            sty.fill(p, x - 8 * s, y - 8 * s, w + 16 * s, h + 16 * s, sty.col("panel"))
        sty.draw_image(p, img, x, y, h, opacity=pr.get("opacity", 1.0))
    return w, h


def _sponsor_ids(rc: RC, pr) -> List[str]:
    if pr.get("source", "shooter") == "shooter":
        return [i for i in rc.track.shooter.sponsor_ids if i in rc.sty.assets]
    return [i for i in pr.get("ids", []) if i in rc.sty.assets]


def el_sponsors(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, pr = rc.sty, el.params
    ids = _sponsor_ids(rc, pr)
    imgs = [sty.image(i) for i in ids]
    imgs = [im for im in imgs if im is not None]
    cycle = float(pr.get("cycle", 0) or 0)
    if cycle > 0 and imgs:
        imgs = [imgs[int(max(0.0, rc.tau) // cycle) % len(imgs)]]
    lh = pr.get("height", 70) * s
    gap = 12 * s
    title = _vt(pr.get("title", ""))
    ft = sty.font(15 * s, "sb", spacing=1.5 * s)
    th = (text_box_h(ft) + 6 * s) if title else 0
    widths = [lh * im.width() / max(1, im.height()) for im in imgs] or [lh * 2]
    if pr.get("layout", "column") == "row":
        w = sum(widths) + gap * (len(widths) - 1) + 24 * s
        h = lh + th + 24 * s
    else:
        w = max(widths + [text_w(ft, title)]) + 24 * s
        h = lh * len(widths) + gap * (len(widths) - 1) + th + 24 * s
    if x is None:
        return w, h
    if not imgs:
        return w, h
    if pr.get("background", True):
        sty.fill(p, x, y, w, h, with_alpha(sty.col("panel"), 200))
    cy = y + 12 * s
    if title:
        draw_text(p, x + w / 2, cy, title, ft, sty.col("label"), Qt.AlignHCenter)
        cy += th
    if pr.get("layout", "column") == "row":
        cx = x + 12 * s
        for im, iw in zip(imgs, widths):
            sty.draw_image(p, im, cx, cy, lh)
            cx += iw + gap
    else:
        for im, iw in zip(imgs, widths):
            sty.draw_image(p, im, x + (w - iw) / 2, cy, lh)
            cy += lh + gap
    return w, h


def el_shape(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty, pr = rc.sty, el.params
    w = pr.get("w", 0.3) * rc.region.width() * el.scale
    h = pr.get("h", 0.07) * rc.region.height() * el.scale
    if x is None:
        return w, h
    fill = rc.color if pr.get("fill") == "shooter" else sty.col(pr.get("fill", "panel"))
    if "opacity" in pr:
        fill = with_alpha(fill, int(255 * pr["opacity"]))
    sty.fill(p, x, y, w, h, fill, min(16 * s, h * 0.3), pr.get("style") or None)
    if pr.get("underline") == "shooter":
        p.fillRect(QRectF(x + 8 * s, y + h - 4 * s, w * 0.6, 4 * s), rc.color)
    if pr.get("stripes"):
        sty.stripes(p, QRectF(x + w - 70 * s, y, 70 * s, min(7 * s, h)), rc.color, 12 * s)
    if pr.get("brackets", True):
        sty.brackets(p, QRectF(x, y, w, h), rc.color, 16 * s, 3 * s, 5 * s)
    return w, h


def el_design(p, rc: RC, el: Element, s: float, x=None, y=None):
    """A design of your own over the whole picture, for the app's figures to be laid on."""
    r, img = rc.region, rc.sty.image((el.params.get("source") or "")[6:])
    if img is None:
        return 0.0, 0.0
    if x is not None:
        p.save()
        p.setOpacity(p.opacity() * float(el.params.get("opacity", 1.0)))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(placed(img, r, el.params.get("fit", "stretch")), img)
        p.restore()
    return r.width(), r.height()


def placed(img: QImage, r: QRectF, fit: str) -> QRectF:
    """Where a picture goes to fill, fit inside or be stretched over an area."""
    if fit == "stretch" or img.isNull():
        return QRectF(r)
    a, b = r.width() / img.width(), r.height() / img.height()
    k = min(a, b) if fit == "contain" else max(a, b)
    w, h = img.width() * k, img.height() * k
    return QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h)


def shown_now(rc: RC, el: Element) -> bool:
    """Whether an element that is only for a part of the clip is to be seen at this moment."""
    when = el.params.get("when", "always")
    if when == "always" or rc.tau > 1e8:
        return True
    last = rc.track.final_time()
    at = "before" if rc.tau < 0 else "after" if last > 0 and rc.tau > last else "run"
    return when == at


def el_gap(p, rc: RC, el: Element, s: float, x=None, y=None):
    sty = rc.sty
    w, h = 210 * s, 78 * s
    if x is None:
        return w, h
    if len(rc.tracks) < 2:
        return w, h
    sty.fill(p, x, y, w, h, sty.col("panel"))
    sts = [HudState(t, rc.tau) for t in rc.tracks]
    draw_text(p, x + w / 2, y + 8 * s, _vt("GAP"), sty.font(17 * s, "sb", spacing=1.3 * s), sty.col("label"),
              Qt.AlignHCenter)
    f1, f2 = sts[0].final, sts[1].final
    txt, col, who = "–", sty.col("label"), ""
    if f1 is not None and f2 is not None and rc.tau >= 0:
        first = 0 if f1 <= f2 else 1
        fa, fb = sorted((f1, f2))
        if rc.tau >= fa:
            txt, col = f"+{min(rc.tau, fb) - fa:.2f}", sty.shooter(first)
            who = rc.tracks[first].shooter.name().upper() + (_vt(" AHEAD") if rc.tau < fb else _vt(" FASTER"))
    draw_text(p, x + w / 2, y + 22 * s, txt, sty.font(40 * s, "xb"), col, Qt.AlignHCenter)
    if who:
        draw_text(p, x + w / 2, y + 60 * s, who, sty.font(13 * s, "sb", spacing=1 * s), col, Qt.AlignHCenter,
                  max_w=w - 12 * s)
    return w, h


def el_hf_gauge(p, rc: RC, el: Element, s: float, x=None, y=None):
    from . import gauges                    # it draws with the tools in here
    return gauges.draw(p, rc, el, s, x, y)


def _el_compare(name):
    def draw(p, rc: RC, el: Element, s: float, x=None, y=None):
        from . import compare_draw
        return getattr(compare_draw, name)(p, rc, el, s, x, y)
    return draw


RENDERERS = {"name_plate": el_name_plate, "clock": el_clock, "shot_timeline": el_shot_timeline,
             "match_name": el_match_name, "stage_name": el_stage_name, "placement": el_placement,
             "splits_list": el_splits_list, "stats_bar": el_stats_bar, "metric": el_metric, "text": el_text,
             "logo": el_logo, "design": el_design, "sponsors": el_sponsors, "shape": el_shape, "gap": el_gap,
             "hf_gauge": el_hf_gauge,
             "reload": _el_compare("reload"), "guns": el_guns,
             **{f"cmp_{q}": _el_compare(q) for q in ("shots", "lead", "parts", "fields", "curve")}}


class _ElStyle:
    """A Style wearing one element's own colours and text size.

    Elements ask the style for every colour and every font at the point of use, so dressing
    an element differently is a matter of handing it a style that answers differently rather
    than threading overrides through fourteen renderers. Anything not overridden falls
    through to the theme, so an element with no settings of its own looks exactly as it did.
    """

    def __init__(self, base: Style, params: dict):
        self._b = base
        self._text = params.get("color") or ""
        self._panel = params.get("panel") or ""
        self._label = params.get("label_color") or ""
        self._k = float(params.get("text_scale", 1.0) or 1.0)

    def __getattr__(self, name):            # fill, brackets, path, tag, draw_image, t, assets…
        return getattr(self._b, name)

    def col(self, key: str) -> QColor:
        if key == "text" and self._text:
            return self._b.col(self._text)
        if key in ("panel", "card") and self._panel:
            return self._b.col(self._panel)
        if key == "label" and self._label:
            return self._b.col(self._label)
        return self._b.col(key)

    def font(self, px: float, w: str = "b", italic: Optional[bool] = None, spacing: float = 0.0) -> QFont:
        return self._b.font(px * self._k, w, italic, spacing * self._k)


def _dressed(rc: RC, el: Element):
    """(style, accent) for this element: its own if it has any, the theme's otherwise."""
    pr = el.params
    sty = rc.sty
    if pr.get("color") or pr.get("panel") or pr.get("label_color") or pr.get("text_scale", 1.0) != 1.0:
        sty = _ElStyle(rc.sty, pr)
    accent = rc.sty.col(pr["accent_color"]) if pr.get("accent_color") else rc.color
    return sty, accent


def _render(p, rc: RC, el: Element, s: float, x=None, y=None):
    """Draw or measure an element with its own colours and text size in force."""
    sty, accent = _dressed(rc, el)
    if sty is rc.sty and accent is rc.color:
        return RENDERERS[el.kind](p, rc, el, s, x, y)
    was_s, was_c = rc.sty, rc.color
    rc.sty, rc.color = sty, accent
    try:
        return RENDERERS[el.kind](p, rc, el, s, x, y)
    finally:
        rc.sty, rc.color = was_s, was_c


def element_rect(rc: RC, el: Element, s: float) -> QRectF:
    w, h = _render(None, rc, el, s)
    r = rc.region
    x = r.left() + el.x * r.width() - {"left": 0, "center": w / 2, "right": w}.get(el.align, 0)
    y = r.top() + el.y * r.height() - (h if el.valign == "bottom" else 0)
    return QRectF(x, y, w, h)


def _anchor_row(rc: RC, live: List[Element], rects: dict, scales: dict, base: float):
    """Put the match, the stage and the placing on either side of the bottom bar.

    The three belong with the bar, so they are placed against it rather than at coordinates
    of their own, which drift off it as the bar's width changes with the picture. The match
    and the stage stack at the left margin, the placing sits at the right, and all of it
    shares the bar's band so the bottom of the frame reads as one piece. Each block is scaled
    to that band rather than keeping its natural size, so nothing towers over its neighbours.

    An element the user has dragged in the editor has `anchor` turned off and is left alone.
    """
    by_kind = {el.kind: el for el in live}
    bar = by_kind.get("stats_bar")
    if bar is None:
        return
    br = rects[bar.id]
    if br.height() <= 0 or br.width() <= 0:
        return
    region = rc.region
    margin = 0.023 * region.width()
    vgap = 6.0 * base

    def anchored(kind):
        el = by_kind.get(kind)
        return el if (el is not None and el.params.get("anchor", "bar") == "bar"
                      and rects[el.id].height() > 0) else None

    def refit(el, want_h):
        """Redraw this element at whatever scale makes it `want_h` tall."""
        r = rects[el.id]
        if r.height() > 0 and want_h > 0:
            scales[el.id] *= want_h / r.height()
            r = element_rect(rc, el, scales[el.id])
            rects[el.id] = r
        return r

    stack = [e for e in (anchored("match_name"), anchored("stage_name")) if e is not None]
    if stack:
        total = sum(rects[e.id].height() for e in stack) + vgap * (len(stack) - 1)
        k = (br.height() - vgap * (len(stack) - 1)) / max(1.0, total - vgap * (len(stack) - 1))
        y = br.top()
        for e in stack:
            r = refit(e, rects[e.id].height() * k)
            rects[e.id] = QRectF(region.left() + margin, y, r.width(), r.height())
            y += r.height() + vgap

    place = anchored("placement")
    if place is not None:
        r = refit(place, br.height())
        rects[place.id] = QRectF(region.right() - margin - r.width(), br.top(),
                                 r.width(), r.height())


def _clear_strip(rc: RC, live: List[Element], rects: dict, scales: dict):
    """What stands right under the timeline gives way when the weapons are shown there."""
    for line in live:
        if line.kind != "shot_timeline" or not line.params.get("guns", True) or not (rc.track.guns and guns.used(rc.track)):
            continue
        r, s = rects[line.id], scales[line.id]
        strip = QRectF(r.left(), r.bottom() - GUN_STRIP * s, r.width(), GUN_STRIP * s)
        for el in live:
            q = rects[el.id]
            if el is not line and el.kind != "shape" and el.valign != "bottom" and q.height() > 0 \
                    and strip.top() - 3 * s <= q.top() < strip.bottom() and q.left() < strip.right() and q.right() > strip.left():
                rects[el.id] = q.translated(0, strip.bottom() + 3 * s - q.top())


# Elements that never take part in an animation that moves the whole element. A panel that
# fills up during the run has to stay where it is, or every new entry drags the box with it.
STILL_KINDS = ("splits_list",)
FRAME_KINDS = ("gap", "design", *COMPARE_KINDS)            # one for the whole picture, not one for each shooter


def _make_room(rc: RC, live: List[Element], rects: dict, scales: dict, base: float) -> List[Element]:
    """Side by side: keep clear of the gap box, which stands across the line between the shooters.

    Whatever would be under it moves away towards its own shooter's side, bars end where it
    begins, and the name plate gives way if that leaves it too little room beside the clock.
    A gap box put somewhere else by the user moves nothing that it does not cover.
    """
    box = rc.gap
    if box is None:
        return live
    left = rc.region.center().x() < box.center().x()
    room = 12.0 * base
    edge = box.left() - room if left else box.right() + room
    out, moved = [], False
    for el in live:
        r = rects[el.id]
        if r.isEmpty() or not r.intersects(box.adjusted(-room, 0, room, 0)):
            out.append(el)
            continue
        moved = True
        if el.kind == "shape":
            # ends just short of the box: a bar has no text to keep away from it
            end = box.left() - room / 2 if left else box.right() + room / 2
            r = QRectF(r.left(), r.top(), end - r.left(), r.height()) if left else \
                QRectF(end, r.top(), r.right() - end, r.height())
            if r.width() > 0:
                share = r.width() / max(1e-6, rc.region.width() * el.scale)
                el = replace(el, params={**el.params, "w": share})
                rects[el.id] = r
        elif left:
            r.moveRight(edge)
        else:
            r.moveLeft(edge)
        out.append(el)
    if moved:
        plates = [el for el in out if el.kind == "name_plate"]
        for el in plates:
            r = rects[el.id]
            stop = min([rects[o.id].left() for o in out if o.kind in ("clock", "metric")
                        and rects[o.id].left() > r.left() and rects[o.id].intersects(
                            QRectF(r.left(), r.top(), rc.region.width(), r.height()))], default=None)
            have = None if stop is None else stop - r.left() - room / 2
            if have is not None and 0 < have < r.width():
                k = max(0.45, have / r.width())
                scales[el.id] *= k
                rects[el.id] = QRectF(r.left(), r.center().y() - r.height() * k / 2, r.width() * k, r.height() * k)
    return out


def draw_elements(p: QPainter, rc: RC, elements: List[Element], hits=None, selected=None, frame_level=False):
    base = scale_for(rc.region) * rc.sty.t.scale
    live = [el for el in elements
            if el.enabled and el.kind in RENDERERS and (frame_level is None or (el.kind in FRAME_KINDS) == frame_level)
            and shown_now(rc, el)]
    rects, scales = {}, {}
    for el in live:
        scales[el.id] = base * (el.scale if el.kind not in ("shape",) else 1.0)
        rects[el.id] = element_rect(rc, el, scales[el.id])
    _anchor_row(rc, live, rects, scales, base)
    _clear_strip(rc, live, rects, scales)
    live = _make_room(rc, live, rects, scales, base)
    # The intro plays over the elements along the top of the picture, left to right. The
    # splits panel is not one of them, even though it begins inside that band: it is a list
    # that fills during the run, and a list that slides in and out is a list you cannot read.
    # It holds its place from the first frame to the last, and the splits animate into it.
    eff, prog = rc.intro
    top_band = rc.region.top() + rc.region.height() * 0.38
    tops = sorted([el for el in live
                   if rects[el.id].top() < top_band and el.kind not in STILL_KINDS and el.kind != "design"],
                  key=lambda e: rects[e.id].center().x())
    order = {el.id: i for i, el in enumerate(tops)}
    for el in live:
        s = scales[el.id]
        r = rects[el.id]
        passes = [intro_fx.Pass()]
        cursor = None
        if eff != "none" and prog < 1.0 and el.id in order:
            t = intro_fx.stagger(prog, order[el.id], len(tops))
            passes = intro_fx.hud_passes(eff, t, r, rc.region, seed=hash(el.id) & 0xFFFF)
            cursor = intro_fx.cursor_rect(eff, t, r)
        for ps in passes:
            p.save()
            if ps.alpha < 1.0:
                p.setOpacity(p.opacity() * ps.alpha)
            if ps.clip is not None:
                p.setClipRect(ps.clip)
            if ps.transform is not None:
                p.setTransform(ps.transform, True)
            _render(p, rc, el, s, r.left(), r.top())
            if ps.tint is not None:
                p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
                p.fillRect(r.adjusted(-4, -4, 4, 4), ps.tint)
            p.restore()
        if cursor is not None:
            p.save()
            p.fillRect(cursor, QColor(255, 255, 255, 210))
            p.restore()
        if hits is not None:
            hits.append((el.id, rc.idx, r))
        if selected == el.id:
            p.save()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255), 2, Qt.DashLine))
            p.drawRect(r.adjusted(-3, -3, 3, 3))
            p.restore()


# ---------------------------------------------------------------------------
# movement trace
# ---------------------------------------------------------------------------
def trace_point_at(trace, t, gap: float = 0.0) -> Optional[Tuple[float, float]]:
    """Where the shooter was at t. With `gap`, None where the samples are further apart than that."""
    if not trace or t < trace[0][0]:
        return None
    ts = [q[0] for q in trace]
    i = int(np.searchsorted(ts, t))
    if i >= len(trace):
        return trace[-1][1], trace[-1][2]
    a, b = trace[max(0, i - 1)], trace[i]
    if b[0] == a[0]:
        return b[1], b[2]
    if gap and b[0] - a[0] > gap and a[0] + 1e-6 < t < b[0] - 1e-6:
        return None
    k = (t - a[0]) / (b[0] - a[0])
    return a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k


LABEL_WHEN = [
    ("always", _tr("All the time")),
    ("start", _tr("Only before the start signal")),
    ("course", _tr("Only during the course of fire")),
    ("start_course", _tr("From the start of the clip until the last shot")),
    ("start_stop", _tr("Before the start signal and after the last shot, not during")),
]


def label_alpha(when: str, tau, past_last: bool, fade: float = 0.35) -> float:
    """How visible the name tag is, 0..1, for the chosen rule. `tau` is seconds from the beep."""
    if when == "always" or tau is None:
        return 1.0
    before = tau < 0
    during = (not before) and (not past_last)
    on = {"start": before,
          "course": during,
          "start_course": before or during,
          "start_stop": before or past_last}.get(when, True)
    if not on:
        return 0.0
    if when in ("start", "start_course") and before and -fade < tau <= 0:
        return max(0.0, -tau / fade)                       # ease out as the beep arrives
    if when == "course" and during and 0 <= tau < fade:
        return tau / fade                                  # ease in as the run starts
    return 1.0


PULSE_S = 0.42             # how long the ring thrown out by a shot takes to spread and fade
SETTLE_S = 0.6             # and how long a new shot's dot takes to shrink to its resting size


def draw_trace(p: QPainter, sty: Style, frame_rect: QRectF, track: Track, src_t: float, color: QColor,
               opacity: float = 1.0, offset_t: float = 0.0, label_on=True,
               above: Optional[QRectF] = None, tag_only=False):
    """`above` is another shooter's name tag to stay clear of. Returns where this one's tag went."""
    placed = None
    opt = sty.t.trace
    # tracking stops at the last shot: the path stops growing there and what was drawn stays on
    # screen, faded back so it doesn't fight the result screen for attention
    shots = track.sorted_shots()
    stop_at = (shots[-1] + offset_t) if shots else None
    upto = src_t if stop_at is None else min(src_t, stop_at)
    # The line is the run, so it starts at the beep. Waiting for it, there is only the name tag.
    begin = track.beep_time + offset_t if track.beep_time is not None else None
    pts = [(t + offset_t, x, y) for t, x, y in track.trace
           if t + offset_t <= upto and (begin is None or t + offset_t > begin)]
    # The head of the line is where the shooter is *now*, not where they were at the last
    # sample taken. The marker above them is placed by trace_point_at(), which interpolates
    # between samples, while this list stops at the newest sample at or before `upto` - so at
    # twelve samples a second the line ended up to a whole sample behind the marker. On a
    # moving shooter that is tens of pixels: the marker sits on them and the line stops short,
    # which reads as the line not following the shooter.
    gap = follow.BRIDGE if track.trace_by == follow.BY else 0.0
    # Lost for a moment, then found again close by: the way between is as good as known, so it is
    # drawn, but dashed, because nobody saw it. A longer gap stays a gap.
    dashed = [(a + offset_t, b + offset_t) for a, b in follow.breaks(track.trace) if b - a <= gap] if gap else []
    head = trace_point_at(track.trace, upto - offset_t, gap)
    if gap and track.trace and track.stop_time is not None and \
            track.trace[-1][0] + follow.GAP < min(upto - offset_t, track.stop_time):
        head = None                 # lost for good before the run was over
    lost = bool(gap) and head is None
    if head is not None and (not pts
                             or abs(head[0] - pts[-1][1]) > 1e-9
                             or abs(head[1] - pts[-1][2]) > 1e-9):
        pts.append((upto, head[0], head[1]))
    waiting = begin is not None and upto < begin
    if begin is not None and not waiting:
        first = trace_point_at(track.trace, track.beep_time, gap)
        if first is not None:
            pts.insert(0, (begin, first[0], first[1]))
    if len(pts) < 2 and not (waiting and head is not None):
        return
    if stop_at is not None and src_t > stop_at:
        after = float(opt.get("after_last", 35)) / 100.0
        if after <= 0.004:
            return
        opacity *= max(0.0, min(1.0, after))
    s = max(0.35, frame_rect.height() / 1080.0)
    lw = float(opt.get("width", 1.0))

    def mp(x, y):
        return QPointF(frame_rect.left() + x * frame_rect.width(), frame_rect.top() + y * frame_rect.height())
    path, guess = QPainterPath(mp(pts[0][1], pts[0][2])), QPainterPath()
    for a, b in zip(pts, pts[1:]):
        # Where the shooter was lost the line stops and starts again. A stroke across the gap
        # would claim they went that way, and nobody saw them do it.
        if gap and b[0] - a[0] > gap:
            path.moveTo(mp(b[1], b[2]))
        elif any(u <= (a[0] + b[0]) / 2 <= v for u, v in dashed):
            guess.moveTo(mp(a[1], a[2]))
            guess.lineTo(mp(b[1], b[2]))
            path.moveTo(mp(b[1], b[2]))
        else:
            path.lineTo(mp(b[1], b[2]))
    p.save()
    p.setOpacity(opacity)
    if not tag_only:
        p.setBrush(Qt.NoBrush)
        if waiting:
            path = QPainterPath()
        if not guess.isEmpty():
            for col, wd in ((QColor(0, 0, 0, 170), 7.5), (color, 4.0)):
                pen = QPen(col, wd * s * lw, Qt.CustomDashLine, Qt.FlatCap)
                pen.setDashPattern([11 / wd, 8 / wd])       # in pen widths, so both layers line up
                p.setPen(pen)
                p.drawPath(guess)
        for col, wd in ((QColor(0, 0, 0, 160), 16), (with_alpha(color, 110), 20), (color, 9),
                        (QColor(255, 255, 255, 170), 2)):
            p.setPen(QPen(col, wd * s * lw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        dots = opt.get("marker_style", "dots") == "dots"
        # Dots on the line mean shots. Time marks look the same, so they give way once there are any.
        if opt.get("beads", True) and not waiting and not (dots and shots and opt.get("markers", True)):
            nxt = pts[0][0] + 0.5
            p.setPen(QPen(color.darker(170), 2 * s))
            p.setBrush(QColor(255, 255, 255))
            for t, x, y in pts:
                if t >= nxt:
                    if not any(q[0] <= t - offset_t <= q[1] for q in track.trace_stops):
                        p.drawEllipse(mp(x, y), 4.5 * s, 4.5 * s)
                    nxt += 0.5
        if opt.get("stops", True):
            for a, b, x, y in track.trace_stops:
                if waiting or (begin is not None and b + offset_t < begin):
                    continue                        # stood there before the run, not during it
                if a + min(autofind.EASE_S, 0.4 * (b - a)) + offset_t <= upto:      # once they are there
                    p.setPen(QPen(QColor(255, 255, 255), 2 * s * lw))
                    p.setBrush(color.darker(170))
                    p.drawEllipse(mp(x, y), 7 * s * lw, 7 * s * lw)
        if opt.get("markers", True) and dots:
            fired = []
            for st in shots:
                age = src_t - (st + offset_t)
                if age < 0:
                    break
                q = trace_point_at(pts, st + offset_t, gap)
                at = next((z for z in track.trace_stops if z[0] <= st <= z[1]), None)
                if q and at:
                    # Tidied into stops, a whole string would land on one spot and look like one
                    # shot. The shooter's own small movements spread them out as they really were.
                    w_, h_ = max(1.0, frame_rect.width()), max(1.0, frame_rect.height())
                    real = trace_point_at(track.trace_full, st, gap) or q
                    dx, dy = (real[0] - at[2]) * w_, (real[1] - at[3]) * h_
                    room = 0.3 * max(0.03, min(track.trace_size or 0.1, 0.4)) * h_
                    k = min(1.0, room / max(1e-6, math.hypot(dx, dy)))      # but never out of the stop
                    q = at[2] + dx * k / w_, at[3] + dy * k / h_
                if q:
                    fired.append((age, mp(*q)))
            p.setBrush(Qt.NoBrush)
            for age, c in fired:
                if age < PULSE_S:
                    k = age / PULSE_S
                    r = (16 + 44 * (1 - (1 - k) ** 2)) * s
                    for col, wd in ((QColor(0, 0, 0, int(120 * (1 - k))), 7.0), (with_alpha(color, int(255 * (1 - k))), 5.0)):
                        p.setPen(QPen(col, wd * s))
                        p.drawEllipse(c, r, r)
            for age, c in fired:
                new = max(0.0, 1.0 - age / SETTLE_S)
                r = (7.5 + 5.5 * new) * s
                p.setPen(Qt.NoPen)
                for col, extra in ((QColor(0, 0, 0, 200), 4.5), (QColor(255, 255, 255), 2.8), (color, 0.0)):
                    p.setBrush(col)
                    p.drawEllipse(c, r + extra * s, r + extra * s)
        elif opt.get("markers", True):
            fsh = sty.font(15 * s, "xb", italic=False)
            for n, st in enumerate(track.sorted_shots()):
                if st + offset_t > src_t:
                    break
                q = trace_point_at(pts, st + offset_t, gap)
                if not q:
                    continue
                c = mp(*q)
                p.setPen(QPen(QColor(255, 255, 255), 1.5 * s))
                p.setBrush(sty.col("shot"))
                p.drawRoundedRect(QRectF(c.x() - 10 * s, c.y() - 10 * s, 20 * s, 20 * s), 3 * s, 3 * s)
                draw_text(p, c.x(), c.y() - text_box_h(fsh) / 2, str(n + 1), fsh, QColor(255, 255, 255), Qt.AlignHCenter)
    # no crosshair on the shooter: only the name, kept clear of the shooter and the gun. The tracked
    # point is the middle of the shooter's box (which includes extended arms and the gun), so the tag
    # goes beyond the edge of that box.
    cur = mp(pts[-1][1], pts[-1][2])
    tau = (src_t - track.beep_time) if track.beep_time is not None else None
    alpha = label_alpha(opt.get("label_when", "always"), tau, stop_at is not None and src_t > stop_at)
    if label_on and not lost and opt.get("label", True) and alpha > 0.01:
        p.setOpacity(min(1.0, (max(opacity, 0.9) if opacity > 0.95 else opacity) * alpha))
        # Keep well clear of the shooter. trace_size is the box that was drawn round them, which
        # misses outstretched arms and the gun, so the tag is pushed out past it by default and the
        # distance is adjustable.
        body = (track.trace_size or 0.12) * frame_rect.height()
        reach = max(body, 0.08 * frame_rect.height())
        gap = reach * (float(opt.get("label_gap", 150)) / 100.0) + 14 * s
        th = 34 * s
        name = track.shooter.name().upper()
        tw = text_w(sty.font(24 * s, "xb"), name) + th * 0.9
        side = opt.get("label_side", "auto")
        if side == "auto":
            side = "above"
        if side == "above":
            x, y = cur.x() - tw / 2, cur.y() - gap - th
        elif side == "below":
            x, y = cur.x() - tw / 2, cur.y() + gap
        elif side == "left":
            x, y = cur.x() - gap - tw, cur.y() - th / 2
        else:
            x, y = cur.x() + gap, cur.y() - th / 2
        # keep it on screen
        x = min(max(x, frame_rect.left() + 4 * s), frame_rect.right() - tw - 4 * s)
        if above is not None and opt.get("label_side", "auto") == "auto":
            # Two tags on the same spot: this one goes clear of the other, over it, or under it when it
            # belongs well below. It has slid there by the time they would touch.
            pad = 6 * s
            side_by = min(x + tw, above.right()) - max(x, above.left()) + 1.8 * th
            over, under = above.top() - th - pad, above.bottom() + pad
            if side_by > 0 and over < y < under:
                to = over if y - above.top() < 0.5 * th and over >= frame_rect.top() + 4 * s else under
                k = min(1.0, side_by / (1.6 * th))
                y += (to - y) * k * k * (3 - 2 * k)
        y = min(max(y, frame_rect.top() + 4 * s), frame_rect.bottom() - th - 4 * s)
        # a thin leader back towards the shooter, so a tag held well away still clearly belongs to
        # them without touching them
        tag_c = QPointF(x + tw / 2, y + th / 2)
        d = QPointF(cur.x() - tag_c.x(), cur.y() - tag_c.y())
        dist = (d.x() ** 2 + d.y() ** 2) ** 0.5
        if dist > th * 1.2:
            ux, uy = d.x() / dist, d.y() / dist
            start = QPointF(tag_c.x() + ux * th * 0.75, tag_c.y() + uy * th * 0.75)
            end = QPointF(cur.x() - ux * reach * 0.55, cur.y() - uy * reach * 0.55)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 120), 3.0 * s))
            p.drawLine(start, end)
            p.setPen(QPen(with_alpha(color, 200), 1.6 * s))
            p.drawLine(start, end)
        sty.tag(p, x, y, th, name, color, sty.col("ink"), 24 * s)
        placed = QRectF(x, y, tw, th)
    p.restore()
    return placed


# ---------------------------------------------------------------------------
# ghost: shooter 2 blended onto shooter 1, only where shooter 2 differs from the background
# ---------------------------------------------------------------------------
def _ghost_cut_out(base, ghost, color, opacity, where, bay2) -> Optional[np.ndarray]:
    """Shooter 2, cut out of their own bay, or None if they are outside the picture.

    Everything close to them that is not the empty bay comes along, the shadow at their feet too.
    Telling dark clothes from shadow is a guess, and when it is wrong half the shooter is missing;
    a bit of shadow too much is hardly seen. Ground stays out, or it would cover shooter 1.
    """
    h, w = base.shape[:2]
    cx, cy, tall = where
    tall = max(12.0, tall)
    if not (-tall < cx < w + tall and -tall < cy < h + tall):
        return None
    n = 128                                             # worked out small, on a square round them
    r = 0.95 * tall
    k = n / (2 * r)
    to = np.float32([[k, 0, (r - cx) * k], [0, k, (r - cy) * k]])

    def small(q):
        q = cv2.warpAffine(q, to, (n, n), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)
        return cv2.GaussianBlur(q, (0, 0), 1.6).astype(np.float32)
    f, b = small(ghost), small(bay2)
    yy, xx = np.mgrid[0:n, 0:n]
    far = np.hypot(xx - n / 2, yy - n / 2) / k / tall    # in body heights
    ring = far > 0.72
    b *= np.clip(np.median((f[ring] + 4) / (b[ring] + 4), 0), 0.6, 1.6)     # the camera's exposure drifts
    light = np.abs((f - b).mean(2)) / (0.18 * b.mean(2) + 4)
    hue = np.abs((f - f.mean(2, keepdims=True)) - (b - b.mean(2, keepdims=True))).max(2) / 6.0
    m = np.clip((np.maximum(light, hue) - 0.55) / 0.6, 0, 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    m *= np.clip((0.70 - far) / 0.12, 0, 1)
    # the range officer is in red, and often close behind
    red = (f[..., 2] - np.maximum(f[..., 0], f[..., 1]) > 45) & (far > 0.3)
    red = cv2.morphologyEx(red.astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    m[cv2.dilate(red, np.ones((7, 7), np.uint8)) > 0] = 0
    m[(cv2.dilate(red, np.ones((31, 31), np.uint8)) > 0) & (far > 0.42)] = 0        # and their head
    _, lab, st, _ = cv2.connectedComponentsWithStats((m > 0.35).astype(np.uint8), 8)
    keep = [i for i in np.unique(lab[(far < 0.28) & (m > 0.35)]) if st[i, cv2.CC_STAT_AREA] > 0.004 * n * n]
    if keep:
        m *= cv2.dilate(np.isin(lab, keep).astype(np.uint8), np.ones((5, 5), np.uint8))
        whole = np.zeros((n, n), np.uint8)               # no holes in a person
        edges, _ = cv2.findContours((m > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(whole, edges, -1, 1, -1)
        m = np.maximum(m, cv2.GaussianBlur(whole.astype(np.float32), (0, 0), 0.8) * whole)
    else:                                                # nothing stands out: softly, the middle of them
        m = np.clip((0.42 - far) / 0.2, 0, 1)

    x0, x1 = max(0, int(cx - r)), min(w, int(cx + r) + 1)
    y0, y1 = max(0, int(cy - r)), min(h, int(cy + r) + 1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    here = to.copy()
    here[:, 2] += here[:, :2] @ np.float32([x0, y0])
    m = np.clip(cv2.warpAffine(m.astype(np.float32), here, (x1 - x0, y1 - y0),
                               flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP), 0, 1)
    under = base[y0:y1, x0:x1]
    solid = np.empty_like(under)
    solid[:] = (color.blue(), color.green(), color.red())
    part = cv2.blendLinear(under, ghost[y0:y1, x0:x1].copy(), 1.0 - m * opacity, m * opacity)
    if keep:                                             # their own colour: a line round them, and a hint in them
        t = max(1.0, h / 720.0)
        body = (cv2.GaussianBlur(m, (0, 0), 1.5 * t) > 0.5).astype(np.uint8)
        wide = 2 * int(round(1.4 * t)) + 1
        line = cv2.dilate(body, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (wide, wide))) - body
        line = cv2.GaussianBlur(line.astype(np.float32), (0, 0), 0.6 * t)
        line = np.maximum(line * min(1.0, opacity + 0.2), 0.14 * m)
        part = cv2.blendLinear(part, solid, 1.0 - line, line)
    out = base.copy()
    out[y0:y1, x0:x1] = part
    return out


def ghost_blend(base: np.ndarray, ghost: np.ndarray, color: QColor, opacity: float,
                where: Optional[Tuple[float, float, float]] = None,
                bay2: Optional[np.ndarray] = None) -> np.ndarray:
    """Shooter 2, tinted, over shooter 1's picture.

    `where` is where shooter 2 stands and how tall they are, in pixels. Nothing further from there
    is taken from the second video: the two are never the same but for the shooters - shadows have
    moved, another RO stands there, the bay is a pixel off - and all of that laid over the first
    picture only makes it look out of focus.

    `bay2` is the second bay with nobody in it. Filmed from another height, walls and ground never
    quite line up with the first bay, and what differs between the two videos is then everything.
    What differs from their own empty bay is the shooter.
    """
    if where is not None and bay2 is not None:
        out = _ghost_cut_out(base, ghost, color, opacity, where, bay2)
        if out is not None:
            return out
    h, w = base.shape[:2]
    sw, sh = max(8, w // 4), max(8, h // 4)
    a = cv2.GaussianBlur(cv2.resize(base, (sw, sh), interpolation=cv2.INTER_AREA), (5, 5), 0)
    b = cv2.GaussianBlur(cv2.resize(ghost, (sw, sh), interpolation=cv2.INTER_AREA), (5, 5), 0)
    d = cv2.cvtColor(cv2.absdiff(a, b), cv2.COLOR_BGR2GRAY)
    _, mb = cv2.threshold(d, 26, 255, cv2.THRESH_BINARY)
    mb = cv2.morphologyEx(mb, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mb = cv2.dilate(mb, np.ones((5, 5), np.uint8))
    if where is not None:
        cx, cy, tall = where[0] * sw / w, where[1] * sh / h, max(6.0, where[2] * sh / h)
        near, core = np.zeros_like(mb), np.zeros_like(mb)
        cv2.circle(near, (int(round(cx)), int(round(cy))), int(round(0.8 * tall)), 255, -1)
        cv2.circle(core, (int(round(cx)), int(round(cy))), int(round(0.4 * tall)), 255, -1)
        mb = cv2.bitwise_and(mb, near)
        n, lab = cv2.connectedComponents(mb, connectivity=8)
        keep = np.unique(lab[(core > 0) & (mb > 0)])       # the person there, not the edge of the next one
        mb = np.where(np.isin(lab, keep), mb, 0).astype(np.uint8)
    edge = cv2.subtract(cv2.dilate(mb, np.ones((3, 3), np.uint8)), cv2.erode(mb, np.ones((3, 3), np.uint8)))
    body = cv2.resize(cv2.GaussianBlur(mb, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)
    edge = cv2.resize(cv2.GaussianBlur(edge, (0, 0), 1.2), (w, h), interpolation=cv2.INTER_LINEAR)
    solid = np.empty_like(base)
    solid[:] = (color.blue(), color.green(), color.red())
    tinted = cv2.addWeighted(ghost, 0.55, solid, 0.45, 0)
    wa = body.astype(np.float32) * (opacity / 255.0)
    out = cv2.blendLinear(base, tinted, 1.0 - wa, wa)
    we = edge.astype(np.float32) * (0.9 / 255.0)
    return cv2.blendLinear(out, solid, 1.0 - we, we)


# ---------------------------------------------------------------------------
# end screen
# ---------------------------------------------------------------------------
CARD_ASPECT = 1.2
_grid_cache: Dict[Tuple[int, int], QImage] = {}

AUTO_STATS = {"hf": ["official_time", "points", "hit_factor", "shots_of_min"],
              "idpa": ["raw_time", "points_down", "idpa_penalties", "idpa_final"],
              "dmr": ["official_time", "dmr_points", "dmr_final", "shots_of_min"]}
AUTO_ROWS = {"hf": ["official_time", "shots_fired", "first_shot", "fastest_split", "average_split", "longest_split"],
             "idpa": ["idpa_final", "shots_fired", "first_shot", "fastest_split", "average_split", "longest_split"],
             "dmr": ["official_time", "dmr_hits", "dmr_time_bonus", "shots_fired", "first_shot",
                     "fastest_split", "average_split"]}


def auto_key(sport: str) -> str:
    """Which default layout a sport gets on the result screen."""
    if scoring.is_hit_factor(sport):
        return "hf"
    return "dmr" if scoring.is_points(sport) else "idpa"


def grid_backdrop(sty: Style, W: int, H: int) -> QImage:
    key = (W, H, sty.t.color("shooter1"), sty.t.color("shooter2"))
    if key in _grid_cache:
        return _grid_cache[key]
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = min(W / 1920, H / 1080)
    step = 48 * s
    p.setPen(QPen(QColor(255, 255, 255, 12), max(1.0, 1 * s)))
    x = 0.0
    while x < W:
        p.drawLine(QPointF(x, 0), QPointF(x, H))
        x += step
    y = 0.0
    while y < H:
        p.drawLine(QPointF(0, y), QPointF(W, y))
        y += step
    for c, cx in ((sty.shooter(0), 0.0), (sty.shooter(1), W)):
        g = QRadialGradient(QPointF(cx, H * 0.55), W * 0.45)
        g.setColorAt(0, with_alpha(c, 60))
        g.setColorAt(1, with_alpha(c, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRect(QRectF(0, 0, W, H))
    p.end()
    _grid_cache[key] = img
    return img


def _target_kind(theme: Theme, sport: str) -> str:
    k = theme.end.target
    if k == "auto":
        return {"IDPA": "idpa", "USPSA": "uspsa", "SRA": "sra"}.get(sport, "ipsc")
    return k


WIN_GOLD = QColor(255, 182, 48)          # tactical amber, not trophy gold
WIN_BADGE = N_("STAGE WIN")


def draw_win_glow(p: QPainter, r: QRectF, prog: Optional[float]):
    """Range rings and a radar sweep behind a winning card - a gun sight, not a firework."""
    t = 0.0 if prog is None else max(0.0, min(1.0, prog))
    cx, cy = r.center().x(), r.center().y()
    reach = math.hypot(r.width(), r.height()) * 0.74
    u = reach / 100.0
    p.save()
    p.translate(cx, cy)
    p.setPen(Qt.NoPen)
    g = QRadialGradient(0, 0, reach)
    g.setColorAt(0.0, with_alpha(WIN_GOLD, 52))
    g.setColorAt(0.62, with_alpha(WIN_GOLD, 20))
    g.setColorAt(1.0, with_alpha(WIN_GOLD, 0))
    p.setBrush(g)
    p.drawEllipse(QPointF(0, 0), reach, reach)
    # range rings, ticked like a scope reticle
    p.setBrush(Qt.NoBrush)
    for frac, alpha, ticked in ((0.58, 34, False), (0.82, 44, True), (1.0, 18, False)):
        rad = reach * frac
        p.setPen(QPen(with_alpha(WIN_GOLD, alpha), 1.3 * u))
        p.drawEllipse(QPointF(0, 0), rad, rad)
        if not ticked:                           # one graduated ring only; three is noise
            continue
        p.setPen(QPen(with_alpha(WIN_GOLD, alpha + 36), 1.9 * u))
        for k in range(12):                      # every 30 degrees, long mark on the quarters
            a = math.radians(k * 30)
            ca, sa = math.cos(a), math.sin(a)
            ln = 7.5 * u if k % 3 == 0 else 4.0 * u
            p.drawLine(QPointF(ca * rad, sa * rad), QPointF(ca * (rad - ln), sa * (rad - ln)))
    # a single sweep with a trailing tail, the way a radar wipes
    if prog is not None:
        head = -90.0 + 360.0 * t
        p.setPen(Qt.NoPen)
        for k in range(18):
            a = head - k * 3.6
            alpha = int(46 * (1.0 - k / 18.0))
            if alpha <= 1:
                continue
            p.setBrush(with_alpha(WIN_GOLD, alpha))
            p.drawPolygon(QPolygonF([
                QPointF(0, 0),
                QPointF(reach * math.cos(math.radians(a - 3.7)), reach * math.sin(math.radians(a - 3.7))),
                QPointF(reach * math.cos(math.radians(a)), reach * math.sin(math.radians(a)))]))
    p.restore()


def draw_win_shine(p: QPainter, r: QRectF, path: QPainterPath, s: float, prog: Optional[float], seed: str):
    """Lock-on rim: corner brackets, graduation ticks and one scan pass. Drawn over the card."""
    t = 1.0 if prog is None else max(0.0, min(1.0, prog))
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(with_alpha(WIN_GOLD, 60), 5.0 * s))
    p.drawPath(path)
    p.setPen(QPen(with_alpha(WIN_GOLD, 230), 2.0 * s))
    p.drawPath(path)
    # corner brackets that close in and lock
    lock = 1.0 if prog is None else min(1.0, max(0.0, t * 2.6))
    off = (34.0 - 26.0 * lock) * s
    arm, th = 46 * s, 4.0 * s
    p.setPen(QPen(with_alpha(WIN_GOLD, int(120 + 135 * lock)), th, Qt.SolidLine, Qt.FlatCap))
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        cx = r.center().x() + sx * (r.width() / 2 + off)
        cy = r.center().y() + sy * (r.height() / 2 + off)
        p.drawLine(QPointF(cx, cy), QPointF(cx - sx * arm, cy))
        p.drawLine(QPointF(cx, cy), QPointF(cx, cy - sy * arm))
    # graduation ticks along the long edges, like a sight rail
    p.setPen(QPen(with_alpha(WIN_GOLD, 150), 2.0 * s))
    for k in range(1, 12):
        x = r.left() + r.width() * k / 12.0
        ln = 13 * s if k % 3 == 0 else 7 * s
        p.drawLine(QPointF(x, r.top() - 3 * s), QPointF(x, r.top() - 3 * s - ln))
        p.drawLine(QPointF(x, r.bottom() + 3 * s), QPointF(x, r.bottom() + 3 * s + ln))
    # one scan pass down the card
    if prog is not None:
        sw = t * 1.8 - 0.3
        if 0.0 <= sw <= 1.0:
            p.setClipPath(path)
            y = r.top() + sw * r.height()
            tail = r.height() * 0.3
            g = QLinearGradient(0, y - tail, 0, y)
            g.setColorAt(0.0, with_alpha(WIN_GOLD, 0))
            g.setColorAt(1.0, with_alpha(WIN_GOLD, 60))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawRect(QRectF(r.left(), y - tail, r.width(), tail))
            p.setPen(QPen(with_alpha(QColor(255, 244, 214), 210), 2.0 * s))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setClipping(False)
    p.restore()


def draw_win_badge(p: QPainter, sty: Style, cx: float, y: float, s: float):
    """An angular slab, corners cut off, chevrons either side of the word."""
    f = sty.font(38 * s, "xb", spacing=5 * s)
    tw = text_w(f, _vt(WIN_BADGE))
    w = tw + 140 * s
    h = 50 * s
    x, cut = cx - w / 2, 15 * s
    p.setPen(Qt.NoPen)
    p.setBrush(WIN_GOLD)
    p.drawPolygon(QPolygonF([QPointF(x + cut, y), QPointF(x + w - cut, y), QPointF(x + w, y + cut),
                             QPointF(x + w, y + h - cut), QPointF(x + w - cut, y + h),
                             QPointF(x + cut, y + h), QPointF(x, y + h - cut), QPointF(x, y + cut)]))
    ink = sty.col("ink")
    for side in (-1, 1):
        bx = cx + side * (tw / 2 + 30 * s)
        for k in range(2):
            ox = bx + side * k * 11 * s
            p.setPen(QPen(ink, 3.4 * s, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(QPointF(ox - side * 6 * s, y + h / 2 - 9 * s), QPointF(ox, y + h / 2))
            p.drawLine(QPointF(ox, y + h / 2), QPointF(ox - side * 6 * s, y + h / 2 + 9 * s))
    draw_text(p, cx, y + (h - text_box_h(f)) / 2, _vt(WIN_BADGE), f, ink, Qt.AlignHCenter)


# The pieces of the result card. The card puts them together, and on a result screen that is arranged by hand each of them
# is an element of its own (see END_ELEMENTS below). `s` is the card's scale: it is 800 wide and 960 tall at 1.
CARD_W = 732.0            # the width inside its edges


def card_panel(p: QPainter, rc: RC, r: QRectF, s: float, win: bool = False, win_anim: Optional[float] = None):
    sty, color = rc.sty, rc.color
    path = sty.path(r.left(), r.top(), r.width(), r.height(), 60 * s,
                    "rounded" if sty.t.shape == "pill" else None)
    if win:
        draw_win_glow(p, r, win_anim)
    p.fillPath(path, sty.col("card"))
    p.setPen(QPen(with_alpha(color, 110), 2 * s))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    sty.brackets(p, r, color, 34 * s, 5 * s, 8 * s)
    return path


def card_name(p: QPainter, rc: RC, x0: float, x1: float, y: float, s: float):
    """The name banner, with the shooter's logo."""
    sty, sh, color, end = rc.sty, rc.track.shooter, rc.color, rc.sty.t.end
    bh = 72 * s
    sty.fill(p, x0, y, x1 - x0, bh, color, 18 * s)
    sty.stripes(p, QRectF(x1 - 64 * s, y, 52 * s, bh), color.darker(115), 16 * s)
    nx = x0 + 30 * s
    logo = sty.image(sh.logo_id) if end.show_logo else None
    if logo:
        nx += sty.draw_image(p, logo, nx, y + 8 * s, bh - 16 * s) + 14 * s
    fn = sty.font(54 * s, "xb")
    draw_text(p, nx, y + (bh - text_box_h(fn)) / 2, sh.name().upper(), fn, sty.col("ink"), max_w=(x1 - nx) * 0.62)
    full = " ".join(v for v in (sh.first_name, sh.last_name) if v).upper()
    draw_text(p, x1 - 80 * s, y + 24 * s, full, sty.font(24 * s, "b"), sty.col("ink"), Qt.AlignRight,
              max_w=(x1 - x0) * 0.3)


def card_info(p: QPainter, rc: RC, x0: float, x1: float, y: float, s: float):
    """Division, class and club, and the sport."""
    sty, sh, sport, end = rc.sty, rc.track.shooter, rc.sport, rc.sty.t.end
    info = " · ".join(v for v in (sh.discipline, sh.classification, sh.club) if v).upper()
    ix = x0 + 8 * s
    clogo = sty.image(sh.club_logo_id) if end.show_logo else None
    if clogo:
        ix += sty.draw_image(p, clogo, ix, y, 28 * s) + 10 * s
    # No cap: the club is written out in full, at its proper size. "S:T ESKIL..." is simply
    # wrong on screen for that club, and nothing else is laid out in this space to compete.
    draw_text(p, ix, y, info, sty.font(23 * s, "b", spacing=0.8 * s), sty.col("text"))
    draw_text(p, x1, y + 3 * s, _vt("{0} STAGE SCORE", sport), sty.font(17 * s, "sb", spacing=1.3 * s), sty.col("label"),
              Qt.AlignRight)


def card_stat(p: QPainter, rc: RC, xx: float, yy: float, ww: float, s: float, key: str, filled=False, accent=None):
    """One of the big numbers."""
    sty, color = rc.sty, rc.color
    hh = 106 * s
    sty.fill(p, xx, yy, ww, hh, color if filled else QColor(0, 0, 0, 165), 14 * s)
    if not filled:
        p.fillRect(QRectF(xx + 14 * s, yy + 12 * s, 6 * s, hh - 24 * s), accent or sty.col("text"))
    ink = sty.col("ink") if filled else sty.col("text")
    dim = sty.col("ink") if filled else sty.col("label")
    head = _vt("SHOTS") if key == "shots_of_min" else _vt(scoring.label(key))
    lw = draw_text(p, xx + 34 * s, yy + 12 * s, head, sty.font(17 * s, "sb", spacing=1.2 * s),
                   dim, max_w=ww - 40 * s)
    if key == "shots_of_min":
        # fired on the left, what the stage asks for on the right, and the verdict by the label
        fired = scoring.fired_count(rc.ctx)
        low = int(getattr(rc.ctx, "min_shots", 0) or 0)
        fv2 = sty.font(58 * s, "xb")
        draw_text(p, xx + 34 * s, yy + 34 * s + (60 * s - fv2.pixelSize()) * 0.75, str(fired), fv2, ink)
        if low:
            fr = sty.font(36 * s, "xb")
            draw_text(p, xx + ww - 18 * s, yy + 52 * s, f"/ {low}", fr, dim, Qt.AlignRight)
            d = fired - low
            tag = _vt("ON COUNT") if d == 0 else (_vt("+{0} MAKE-UP", d) if d > 0 else _vt("{0} SHORT", -d))
            tc = sty.col("fast") if d == 0 else (sty.col("shot") if d > 0 else sty.col("slow"))
            ftag = sty.font(15 * s, "sb", spacing=0.5 * s)
            tgw = text_w(ftag, tag)
            tx = min(xx + 34 * s + lw + 12 * s, xx + ww - tgw - 30 * s)
            sty.fill(p, tx, yy + 9 * s, tgw + 16 * s, 22 * s, with_alpha(tc, 55), 5 * s)
            draw_text(p, tx + 8 * s, yy + 11 * s, tag, ftag, sty.col("ink") if filled else tc)
        return
    val = rc.value(key)
    # On a shot count, say what the stage required and what that difference means. Without it the
    # number alone cannot tell a clean run from one that needed make-ups.
    note, note_col, note_w = "", None, 0.0
    mk = scoring.makeups(rc.ctx) if key in ("shots_fired", "shots", "shots_of_min") else None
    if mk:
        fired, low, d = mk
        note = _vt("MIN {0}", low)
        note += _vt("  ·  ON COUNT") if d == 0 else (_vt("  ·  +{0} MAKE-UP", d) if d > 0 else _vt("  ·  {0} SHORT", -d))
        note_col = sty.col("fast") if d == 0 else (sty.col("shot") if d > 0 else sty.col("slow"))
        fn2 = sty.font(18 * s, "sb", spacing=0.6 * s)
        note_w = text_w(fn2, note) + 16 * s
        draw_text(p, xx + ww - 14 * s, yy + hh - 28 * s, note, fn2,
                  sty.col("ink") if filled else note_col, Qt.AlignRight)
    fv = sty.font(60 * s, "xb")
    while text_w(fv, val) > ww - 50 * s - note_w * 0.35 and fv.pixelSize() > 12:
        fv.setPixelSize(fv.pixelSize() - 2)
    draw_text(p, xx + 34 * s, yy + 32 * s + (60 * s - fv.pixelSize()) * 0.75, val, fv,
              sty.col("ink") if filled else sty.col("text"))


def card_target(p: QPainter, rc: RC, cx: float, top: float, s: float, holes: Optional[float] = None) -> float:
    """The target with the hits. Gives the y where it ends."""
    sty, end = rc.sty, rc.sty.t.end
    kind = _target_kind(sty.t, rc.sport)
    custom = sty.image(end.custom_target) if kind == "custom" else None
    tw = card_target_w(rc) * s
    return draw_target(p, sty, kind, cx, top, tw, rc.track.shooter, s, custom, holes,
                       seed=f"{rc.track.video_path}|{rc.idx}")


def card_target_w(rc: RC) -> float:
    kind = _target_kind(rc.sty.t, rc.sport)
    return min(206.0, 236.0 / target_ratio(kind, rc.sty.image(rc.sty.t.end.custom_target) if kind == "custom" else None))


def card_chips(p: QPainter, rc: RC, x0: float, x1: float, cy: float, s: float):
    """How many of each hit."""
    sty = rc.sty
    chips = zone_legend(rc.sport, rc.track.shooter)
    cw_ = (x1 - x0) / len(chips)
    for i, (lab, v, ck) in enumerate(chips):
        cx_ = x0 + i * cw_
        c = sty.col(ck)
        sty.fill(p, cx_ + 4 * s, cy, cw_ - 8 * s, 40 * s, with_alpha(c, 200) if v and ck == "shot" else
                 QColor(0, 0, 0, 150), 8 * s)
        p.fillRect(QRectF(cx_ + 10 * s, cy + 8 * s, 6 * s, 24 * s), c)
        draw_text(p, cx_ + 24 * s, cy + 9 * s, lab, sty.font(18 * s, "sb"), sty.col("label"))
        draw_text(p, cx_ + cw_ - 14 * s, cy + 4 * s, str(v), sty.font(28 * s, "xb"), sty.col("text"), Qt.AlignRight)


def card_rows(p: QPainter, rc: RC, x0: float, x1: float, y: float, s: float, rows, bottom_limit: float):
    """The run in figures, a row for each."""
    sty, color = rc.sty, rc.color
    p.fillRect(QRectF(x0, y, 14 * s, 26 * s), color)
    draw_text(p, x0 + 24 * s, y + 1 * s, _vt("RUN BREAKDOWN"), sty.font(20 * s, "xb", spacing=1 * s), sty.col("text"))
    p.setPen(QPen(with_alpha(color, 180), 2 * s))
    p.drawLine(QPointF(x0 + 190 * s, y + 14 * s), QPointF(x1, y + 14 * s))
    y += 40 * s
    rh = 37 * s
    colors = {"fastest_split": sty.col("best"), "longest_split": sty.col("transition"),
              "official_time": color, "idpa_final": color, "hit_factor": color}
    for key in rows:
        if y + rh > bottom_limit:
            break
        c = colors.get(key, sty.col("text"))
        p.fillRect(QRectF(x0 + 2 * s, y + 6 * s, 6 * s, rh - 12 * s), c)
        lw = draw_text(p, x0 + 30 * s, y + 5 * s, _vt(scoring.label(key)), sty.font(23 * s, "b", spacing=1 * s),
                       sty.col("text"))
        val = rc.value(key)
        # A shot count on its own cannot say whether the run needed make-ups. With a stage minimum
        # entered, the row reads "15 / 12" and carries the verdict beside its label.
        mk = scoring.makeups(rc.ctx) if key in ("shots_fired", "shots", "shots_of_min") else None
        if mk:
            fired, low, d = mk
            val = f"{fired} / {low}"
            tag = _vt("ON COUNT") if d == 0 else (_vt("+{0} MAKE-UP", d) if d > 0 else _vt("{0} SHORT", -d))
            tc = sty.col("fast") if d == 0 else (sty.col("shot") if d > 0 else sty.col("slow"))
            ftag = sty.font(18 * s, "sb", spacing=0.6 * s)
            tx = x0 + 30 * s + lw + 16 * s
            tagw = text_w(ftag, tag)
            sty.fill(p, tx, y + 6 * s, tagw + 18 * s, rh - 14 * s, with_alpha(tc, 46), 6 * s)
            draw_text(p, tx + 9 * s, y + 9 * s, tag, ftag, tc)
        unit = scoring.METRICS[key].unit if key in scoring.METRICS and val not in ("-", "") else ""
        uw = draw_text(p, x1, y + 13 * s, unit, sty.font(16 * s, "sb"), sty.col("label"), Qt.AlignRight) if unit else 0
        draw_text(p, x1 - uw - 6 * s, y + 1 * s, val, sty.font(31 * s, "xb"), c, Qt.AlignRight)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1 * s))
        p.drawLine(QPointF(x0 + 30 * s, y + rh), QPointF(x1, y + rh))
        y += rh


def card_sponsors(p: QPainter, rc: RC, cx: float, width: float, sy: float, s: float, spons):
    sty = rc.sty
    widths = [46 * s * im.width() / max(1, im.height()) for im in spons]
    total = sum(widths) + 20 * s * (len(widths) - 1)
    k = min(1.0, width / max(1.0, total))
    sx = cx - total * k / 2
    for im, iw in zip(spons, widths):
        sty.draw_image(p, im, sx, sy, 46 * s * k)
        sx += (iw + 20 * s) * k


def card_footer(p: QPainter, rc: RC, cx: float, fy: float, s: float, footer: str, footer_color: Optional[QColor], win: bool):
    """Who won, or by how much it was lost."""
    sty, color = rc.sty, rc.color
    f = sty.font(40 * s, "xb", spacing=1 * s)
    fw = text_w(f, footer) + 50 * s
    if win and footer == WIN_BADGE:
        draw_win_badge(p, sty, cx, fy, s)
    elif footer_color is None:
        sty.fill(p, cx - fw / 2, fy, fw, 50 * s, color, 12 * s)
        draw_text(p, cx, fy + (50 * s - text_box_h(f)) / 2, footer, f, sty.col("ink"), Qt.AlignHCenter)
    else:
        draw_text(p, cx, fy + 4 * s, footer, f, footer_color, Qt.AlignHCenter)


def card_dq(p: QPainter, rc: RC, r: QRectF, s: float):
    sty = rc.sty
    p.save()
    p.translate(r.center())
    p.rotate(-12)
    bw = r.width()
    sty.fill(p, -bw / 2, -60 * s, bw, 120 * s, with_alpha(sty.col("shot"), 240), 30 * s)
    draw_text(p, 0, -48 * s, _vt("DQ · DISQUALIFIED"), sty.font(80 * s, "xb"), QColor(255, 255, 255), Qt.AlignHCenter)
    p.restore()


def draw_result_card(p: QPainter, sty: Style, r: QRectF, track: Track, idx: int, sport: str, title: str,
                     footer: str = "", footer_color: Optional[QColor] = None,
                     holes: Optional[float] = None, min_shots: int = 0,
                     win: bool = False, win_anim: Optional[float] = None,
                     dmr_limit: float = 0.0, dmr_factor: float = 1.0):
    sh, end = track.shooter, sty.t.end
    s = r.width() / 800.0
    rc = RC(sty, track, idx, 1e9, sport, title, 250, r, min_shots=min_shots,
            dmr_limit=dmr_limit, dmr_factor=dmr_factor)
    path = card_panel(p, rc, r, s, win, win_anim)
    x0, x1 = r.left() + 34 * s, r.right() - 34 * s
    y = r.top() + 24 * s
    draw_text(p, r.center().x(), y, (end.title or title or _vt("STAGE RESULT")).upper(), sty.font(38 * s, "xb"),
              sty.col("text"), Qt.AlignHCenter, max_w=r.width() - 60 * s)
    y += 62 * s
    card_name(p, rc, x0, x1, y, s)
    y += 72 * s + 12 * s
    card_info(p, rc, x0, x1, y, s)
    y += 48 * s

    # 4 stat boxes around the target
    stats = card_stats(rc)
    colw = 236 * s
    card_stat(p, rc, x0, y, colw, s, stats[0])
    card_stat(p, rc, x0, y + 124 * s, colw, s, stats[1], accent=sty.col("fast"))
    card_stat(p, rc, x1 - colw, y, colw, s, stats[2], filled=True)
    card_stat(p, rc, x1 - colw, y + 124 * s, colw, s, stats[3], accent=sty.col("zone_a"))
    if _target_kind(sty.t, sport) != "none":
        tb = card_target(p, rc, r.center().x(), y - 2 * s, s, holes)
    else:
        tb = y + 230 * s
    cy = max(tb + 10 * s, y + 250 * s)
    card_chips(p, rc, x0, x1, cy, s)
    y = cy + 58 * s
    spons = card_sponsor_images(rc)
    bottom_limit = r.bottom() - (74 if footer else 20) * s - (66 * s if spons else 0)
    card_rows(p, rc, x0, x1, y, s, end.rows or AUTO_ROWS[auto_key(sport)], bottom_limit)
    if spons:
        card_sponsors(p, rc, r.center().x(), x1 - x0, r.bottom() - (74 if footer else 20) * s - 56 * s, s, spons)
    if footer:
        card_footer(p, rc, r.center().x(), r.bottom() - 64 * s, s, footer, footer_color, win)
    if sh.dq:
        card_dq(p, rc, r, s)
    if win:
        draw_win_shine(p, r, path, s, win_anim, f"{track.video_path}|{idx}")


def card_stats(rc: RC) -> List[str]:
    stats = list(rc.sty.t.end.stats or AUTO_STATS[auto_key(rc.sport)])[:4]
    return stats + ["shots_fired"] * (4 - len(stats))


def card_sponsor_images(rc: RC) -> list:
    got = [rc.sty.image(i) for i in rc.track.shooter.sponsor_ids] if rc.sty.t.end.show_sponsors else []
    return [im for im in got if im is not None]


# ---------------------------------------------------------------------------
# the same pieces as elements, for a result screen arranged by hand
# ---------------------------------------------------------------------------
def _end_piece(width, height, draw):
    """(w, h) in the card's measures, either a number or something worked out from the element."""
    def el(p, rc: RC, e: Element, s: float, x=None, y=None):
        w = e.params.get("w", width) * s if width else 0
        h = (height(rc, e) if callable(height) else e.params.get("h", height)) * s
        if x is not None:
            draw(p, rc, e, x, y, w, h, s)
        return w, h
    return el


def _end_rows_of(rc, e):
    return e.params.get("rows") or rc.sty.t.end.rows or AUTO_ROWS[auto_key(rc.sport)]


def _end_stat_key(rc, e):
    return e.params.get("metric") or card_stats(rc)[int(e.params.get("box", 0)) % 4]


def el_end_target(p, rc: RC, e: Element, s: float, x=None, y=None):
    kind = _target_kind(rc.sty.t, rc.sport)
    if kind == "none":
        return 0.0, 0.0
    w = card_target_w(rc) * s
    h = w * target_ratio(kind, rc.sty.image(rc.sty.t.end.custom_target) if kind == "custom" else None)
    if x is not None:
        card_target(p, rc, x + w / 2, y, s, rc.end.holes)
    return w, h


def el_end_title(p, rc: RC, e: Element, s: float, x=None, y=None):
    txt = (e.params.get("text") or rc.sty.t.end.title or rc.stage or _vt("STAGE RESULT")).upper()
    f = rc.sty.font(38 * s, "xb")
    w = min(text_w(f, txt), 740 * s)
    if x is not None:
        draw_text(p, x, y, txt, f, rc.sty.col("text"), max_w=740 * s)
    return w, text_box_h(f)


def el_end_sponsors(p, rc: RC, e: Element, s: float, x=None, y=None):
    got = card_sponsor_images(rc)
    w, h = (e.params.get("w", CARD_W) * s, 46 * s) if got else (0.0, 0.0)
    if x is not None and got:
        card_sponsors(p, rc, x + w / 2, w, y, s, got)
    return w, h


def el_end_footer(p, rc: RC, e: Element, s: float, x=None, y=None):
    txt = rc.end.footer
    if not txt:
        return 0.0, 0.0
    f = rc.sty.font(40 * s, "xb", spacing=1 * s)
    w = text_w(f, txt) + 50 * s
    if x is not None:
        card_footer(p, rc, x + w / 2, y, s, txt, rc.end.footer_color, rc.end.win)
    return w, 50 * s


def _draw_panel(p, rc, e, x, y, w, h, s):
    r = QRectF(x, y, w, h)
    path = card_panel(p, rc, r, s, rc.end.win, rc.end.win_anim)
    if rc.end.win:
        draw_win_shine(p, r, path, s, rc.end.win_anim, f"{rc.track.video_path}|{rc.idx}")


RENDERERS.update({
    "end_panel": _end_piece(800.0, 960.0, _draw_panel),
    "end_title": el_end_title,
    "end_name": _end_piece(CARD_W, 72.0, lambda p, rc, e, x, y, w, h, s: card_name(p, rc, x, x + w, y, s)),
    "end_info": _end_piece(CARD_W, 30.0, lambda p, rc, e, x, y, w, h, s: card_info(p, rc, x, x + w, y, s)),
    "end_stat": _end_piece(236.0, lambda rc, e: 106.0, lambda p, rc, e, x, y, w, h, s: card_stat(
        p, rc, x, y, w, s, _end_stat_key(rc, e), bool(e.params.get("filled", False)),
        rc.sty.col(e.params["accent"]) if e.params.get("accent") else None)),
    "end_target": el_end_target,
    "end_chips": _end_piece(CARD_W, 40.0, lambda p, rc, e, x, y, w, h, s: card_chips(p, rc, x, x + w, y, s)),
    "end_rows": _end_piece(CARD_W, lambda rc, e: 40.0 + 37.0 * len(_end_rows_of(rc, e)), lambda p, rc, e, x, y, w, h, s: card_rows(
        p, rc, x, x + w, y, s, _end_rows_of(rc, e), y + h + s)),
    "end_sponsors": el_end_sponsors,
    "end_footer": el_end_footer,
})


def end_elements(theme: Theme, sport: str, shooters: Sequence, region: QRectF, two: bool = False) -> List[Element]:
    """The result card taken apart: every piece an element, lying where the card has it."""
    k = scale_for(region) * theme.scale
    W = region.width() * (2 if two else 1)
    margin = min(W, region.height()) * 0.04
    cw = min((region.height() - 2 * margin) / CARD_ASPECT, (W - 3 * margin) / 2 if two else W - 2 * margin)
    s = cw / 800.0
    x0, y0 = (region.width() - cw) / 2, (region.height() - cw * CARD_ASPECT) / 2

    def at(kind, x, y, align="left", **params):
        return Element(kind, round((x0 + x * s) / region.width(), 5), round((y0 + y * s) / region.height(), 5), align,
                       scale=round(s / k, 5), params=params)
    any_spons = theme.end.show_sponsors and any(sh.sponsor_ids for sh in shooters)
    foot = two or any(getattr(sh, "stage_win", False) for sh in shooters)
    kind = _target_kind(theme, sport)
    ratio = target_ratio(kind, None)
    low = max(216 + min(206.0, 236.0 / ratio) * ratio + 10, 468) if kind != "none" else 468
    room = 960 - (74 if foot else 20) - (66 if any_spons else 0) - (low + 58 + 40)
    rows = list(theme.end.rows or AUTO_ROWS[auto_key(sport)])[:max(0, int((room + 0.5) // 37))]
    return [
        at("end_panel", 0, 0),
        at("end_title", 400, 24, "center"),
        at("end_name", 34, 86),
        at("end_info", 34, 170),
        at("end_stat", 34, 218, box=0),
        at("end_stat", 34, 342, box=1, accent="fast"),
        at("end_stat", 530, 218, box=2, filled=True),
        at("end_stat", 530, 342, box=3, accent="zone_a"),
        at("end_target", 400, 216, "center"),
        at("end_chips", 34, low),
        at("end_rows", 34, low + 58, rows=rows),
        at("end_sponsors", 34, 960 - (74 if foot else 20) - 56),
        at("end_footer", 400, 896, "center"),
    ]


# How the result screen arrives and leaves. Each is a transform of the cards over 0..1.
EFFECTS = [
    ("none", _tr("None – appears at once")),
    ("fade", _tr("Fade")),
    ("zoom", _tr("Zoom in")),
    ("punch", _tr("Punch in – overshoot and settle")),
    ("bounce", _tr("Bounce")),
    ("explode", _tr("Explode – flies in from huge")),
    ("slide_up", _tr("Slide up")),
    ("slide_down", _tr("Slide down")),
    ("slide_left", _tr("Slide in from the right")),
    ("wipe", _tr("Wipe across")),
    ("spin", _tr("Spin in")),
]
EFFECT_KEYS = [k for k, _ in EFFECTS]


def _ease_out(x: float) -> float:
    return 1 - (1 - x) ** 3


def _ease_back(x: float, overshoot: float = 1.7) -> float:
    """Goes past 1 and settles back – the 'punch' feel."""
    c = overshoot + 1
    return 1 + c * (x - 1) ** 3 + overshoot * (x - 1) ** 2


def _ease_bounce(x: float) -> float:
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


def effect_transform(effect: str, prog: float, leaving: bool, W: float, H: float):
    """(opacity, QTransform, clip_width_fraction) for a result screen at `prog` through its
    arrival (or its exit, when `leaving`)."""
    from PySide6.QtGui import QTransform
    prog = max(0.0, min(1.0, prog))
    x = 1.0 - prog if leaving else prog       # 0 = off screen / invisible, 1 = in place
    t = QTransform()
    alpha, clip = 1.0, 1.0
    cx, cy = W / 2, H / 2
    if effect == "none":
        alpha = 1.0 if x > 0 else 0.0
    elif effect == "fade":
        alpha = x
    elif effect == "zoom":
        alpha = x
        k = 0.55 + 0.45 * _ease_out(x)
        t.translate(cx, cy)
        t.scale(k, k)
        t.translate(-cx, -cy)
    elif effect == "punch":
        alpha = min(1.0, x * 2)
        k = _ease_back(x) if not leaving else 0.6 + 0.4 * x
        t.translate(cx, cy)
        t.scale(max(0.05, k), max(0.05, k))
        t.translate(-cx, -cy)
    elif effect == "bounce":
        alpha = min(1.0, x * 2.5)
        k = _ease_bounce(x) if x > 0 else 0.0
        t.translate(cx, cy + (1 - k) * H * 0.35)
        t.translate(-cx, -cy)
    elif effect == "explode":
        alpha = x
        k = 1.0 + (1.0 - _ease_out(x)) * 2.2       # starts huge, slams into place
        t.translate(cx, cy)
        t.scale(k, k)
        t.translate(-cx, -cy)
    elif effect in ("slide_up", "slide_down", "slide_left"):
        alpha = min(1.0, x * 2)
        d = (1 - _ease_out(x))
        dx = W * d if effect == "slide_left" else 0.0
        dy = (H * d) if effect == "slide_up" else (-H * d if effect == "slide_down" else 0.0)
        t.translate(dx, dy)
    elif effect == "wipe":
        clip = x
    elif effect == "spin":
        alpha = x
        k = 0.3 + 0.7 * _ease_out(x)
        t.translate(cx, cy)
        t.rotate(-180 * (1 - _ease_out(x)))
        t.scale(k, k)
        t.translate(-cx, -cy)
    else:
        alpha = x
    return max(0.0, min(1.0, alpha)), t, max(0.0, min(1.0, clip))


def draw_end_screen(p: QPainter, sty: Style, W: int, H: int, tracks: List[Track], sport: str, title: str,
                    fade: float, effect: str = "fade", leaving: bool = False,
                    holes: Optional[float] = None, min_shots: int = 0, anim: Optional[float] = None,
                    dmr_limit: float = 0.0, dmr_factor: float = 1.0, rcs: Sequence[RC] = (), hits=None, selected=None):
    fade = max(0.0, min(1.0, fade))
    alpha, xform, clip = effect_transform(effect, fade, leaving, W, H)
    if alpha <= 0.001 or clip <= 0.001:
        return
    p.save()
    p.setOpacity(alpha)                      # backdrop just fades; only the cards are transformed
    if sty.t.end.background == "grid":
        p.drawImage(0, 0, grid_backdrop(sty, W, H))
    elif sty.t.end.background == "solid":
        p.fillRect(QRectF(0, 0, W, H), sty.col("card"))
    own = sty.image(sty.t.end.image) if sty.t.end.background == "image" or sty.t.end.mode == "image" else None
    if own is not None:
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setClipRect(QRectF(0, 0, W, H))
        p.drawImage(placed(own, QRectF(0, 0, W, H), sty.t.end.image_fit), own)
    if sty.t.end.mode == "image":
        p.restore()
        return
    if clip < 1.0:
        p.setClipRect(QRectF(0, 0, W * clip, H))
    p.setTransform(xform, True)
    n = len(tracks)
    margin = min(W, H) * 0.04
    footers = [("", None)] * n
    wins = [bool(getattr(t.shooter, "stage_win", False)) for t in tracks]
    if n == 2:
        sc = [scoring.final_score(t, sport, dmr_limit, dmr_factor) for t in tracks]
        if sc[0] != sc[1] and max(sc) > 0:
            win = 0 if scoring.better(sc[0], sc[1], sport) else 1
            lose = 1 - win
            if scoring.is_hit_factor(sport):
                diff = _vt("HF −{0:.4f}", sc[win] - sc[lose])
            elif scoring.is_points(sport):
                diff = _vt("−{0:.2f} pts", sc[win] - sc[lose])
            else:
                diff = f"+{sc[lose] - sc[win]:.2f} s"
            footers = [(WIN_BADGE, None) if i == win else (diff, sty.col("label")) for i in range(2)]
    if sty.t.end.mode == "free":
        for i, rc in enumerate(rcs):
            ft = footers[i] if footers[i][0] or not wins[i] else (WIN_BADGE, None)
            rc.end = EndState(holes, wins[i] or ft[0] == WIN_BADGE, anim, *ft)
            els = [e for e in sty.t.end.elements if i == 0 or e.kind != "design"]
            draw_elements(p, rc, els, hits, selected, frame_level=None)
            if rc.track.shooter.dq:
                k = rc.region.width() / 1100.0
                card_dq(p, rc, rc.region.adjusted(40 * k, 0, -40 * k, 0), k)
        p.restore()
        return
    if n == 2:
        cw = min((W - 3 * margin) / 2, (H - 2 * margin) / CARD_ASPECT)
        xs = [W / 2 - cw - margin / 2, W / 2 + margin / 2]
    else:
        cw = min((H - 2 * margin) / CARD_ASPECT, W - 2 * margin)
        xs = [(W - cw) / 2]
    ch = cw * CARD_ASPECT
    for i, t in enumerate(tracks):
        off = 0.0 if effect != "fade" else (1 - fade) * 40 * (1 if i == 0 else -1)
        ft = footers[i]
        if wins[i] and not ft[0]:
            ft = (WIN_BADGE, None)
        draw_result_card(p, sty, QRectF(xs[i] + off, (H - ch) / 2, cw, ch), t, i, sport, title, *ft,
                         holes=holes, min_shots=min_shots,
                         win=wins[i] or ft[0] == WIN_BADGE, win_anim=anim,
                         dmr_limit=dmr_limit, dmr_factor=dmr_factor)
    p.restore()


# ---------------------------------------------------------------------------
# Composition
# ---------------------------------------------------------------------------
class Composer:
    """Turns (tau, source frames) into a finished output frame for the chosen mode."""

    def __init__(self, project: Project, infos: Sequence):
        self.pr = project
        self.infos = list(infos)
        self._layout()

    def style(self) -> Style:
        return Style(self.pr.theme, self.pr.assets)

    def _layout(self):
        pr, ex = self.pr, self.pr.export
        self.columns = []
        if pr.mode == MODE_SBS and len(self.infos) >= 2 and pr.layout != LAYOUT_GHOST:
            H = ex.max_height if ex.max_height > 0 else max(i.height for i in self.infos[:2])
            ws = [H * i.width / max(1, i.height) for i in self.infos[:2]]
            maxw = 1920 * H / 1080
            k = min(1.0, maxw / sum(ws))
            Hk = H * k
            Hc = max(Hk, sum(w * k for w in ws) * 9 / 16)
            y0 = (Hc - Hk) / 2
            self.panels = []
            x = 0.0
            for w in ws:
                self.panels.append(QRectF(x, y0, w * k, Hk))
                self.columns.append(QRectF(x, 0, w * k, Hc))
                x += w * k
            self.W, self.H = even(x), even(Hc)
        else:
            i = self.infos[0]
            k = min(1.0, ex.max_height / max(1, min(i.height, i.width))) if ex.max_height > 0 else 1.0
            self.W, self.H = even(i.width * k), even(i.height * k)
            self.panels = [QRectF(0, 0, self.W, self.H)]
        # An overlay made for upright video is laid out on the upright picture itself. Any other is part of the wide one,
        # which is then fitted into it as a whole.
        self.film = self.W, self.H
        self.upright = upright(pr)
        if self.upright:
            self.W, self.H = vertical.REEL_W, vertical.REEL_H

    def tracks(self) -> List[Track]:
        return self.pr.tracks[:2 if self.pr.mode == MODE_SBS else 1]

    def limits(self) -> Tuple[float, float]:
        """How far the trim handles can go, in seconds from the beep: the whole of the video."""
        lo, hi = -1e9, 1e9
        for t, info in zip(self.tracks(), self.infos):
            b = t.beep_time or 0.0
            lo = max(lo, -b)
            hi = min(hi, info.duration - b - 0.05)
        if lo > hi:
            lo, hi = 0.0, max(0.5, hi)
        return lo, hi

    def auto_range(self) -> Tuple[float, float]:
        """Where the clip would start and the action end without a trim: preroll before the beep,
        postroll after the last shot."""
        ex = self.pr.export
        lo, hi = self.limits()
        start = max(lo, -ex.preroll)
        end = max([t.final_time() for t in self.tracks()] + [0.5]) + ex.postroll
        return start, max(start + 0.2, min(hi, end))

    def tau_range(self) -> Tuple[float, float, float]:
        """(first frame, end of the action, end of everything), in seconds from the beep."""
        ex = self.pr.export
        lo, hi = self.limits()
        a_start, a_end = self.auto_range()
        start = a_start if ex.trim_in is None else max(lo, min(hi - 0.2, ex.trim_in))
        end = a_end if ex.trim_out is None else max(start + 0.2, min(hi, ex.trim_out))
        return start, end, end + (ex.end_total() if self.has_end() else 0.0)

    def has_end(self) -> bool:
        return self.pr.theme.end.mode != "none" and getattr(self.pr.export, "end_show", True)

    def src_time(self, i: int, tau: float) -> float:
        return (self.pr.tracks[i].beep_time or 0.0) + tau

    @staticmethod
    def _fit(frame: np.ndarray, w: int, h: int) -> np.ndarray:
        if frame.shape[1] == w and frame.shape[0] == h:
            return frame
        return cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)

    def alignment(self):
        """Bay alignment of video 2 onto video 1 (ghost overlay), if it has been worked out."""
        if len(self.pr.tracks) < 2:
            return None
        from .register import cached
        return cached(self.pr.tracks[0].video_path, self.pr.tracks[1].video_path)

    def comparison(self):
        """The two shooters compared, or None. Worked out again only when something it rests on changes."""
        if self.pr.mode != MODE_SBS or len(self.pr.tracks) < 2:
            return None
        a, b = self.pr.tracks[:2]
        al = self.alignment()
        key = (id(al), *[(t.beep_time, t.stop_time, tuple(t.shots), len(t.trace_full), len(t.trace), t.trace[-1:],
                          tuple(t.trace_stops), t.trace_size, tuple(map(tuple, t.shot_marks)), t.place_by_hand,
                          tuple(t.place_starts), tuple(t.place_needs), t.shooter.score, t.shooter.official_time,
                          t.shooter.dq, t.shooter.stage_best_hf) for t in (a, b)])
        if getattr(self, "_cmp_key", None) != key:
            mapped = self._ghost_track(b) if al is not None and (b.trace or b.trace_full) else None
            self._cmp_key, self._cmp = key, compare.of(self.pr, mapped)
        return self._cmp

    def _ghost_track(self, t2: Track) -> Track:
        """Shooter 2's trace mapped onto video 1's bay (same moment of the run in both videos)."""
        al = self.alignment()
        t1 = self.pr.tracks[0]
        if al is None or not t2.trace or t1.beep_time is None or t2.beep_time is None:
            return t2
        key = (id(al), len(t2.trace), t2.trace[0], t2.trace[-1], t1.beep_time, t2.beep_time)
        if getattr(self, "_ghost_key", None) != key:
            import copy as _copy
            m = _copy.copy(t2)
            m.trace = [(tt, *al.map_point(x, y, t1.beep_time + (tt - t2.beep_time), tt)) for tt, x, y in t2.trace]
            m.trace_full = [(tt, *al.map_point(x, y, t1.beep_time + (tt - t2.beep_time), tt)) for tt, x, y in t2.trace_full]
            m.trace_stops = [(a, b, *al.map_point(x, y, t1.beep_time + (a - t2.beep_time), a))
                             for a, b, x, y in t2.trace_stops]
            self._ghost_key, self._ghost_mapped = key, m
        return self._ghost_mapped

    def _ghost_tall(self, t2: Track, tau: float) -> float:
        """How tall shooter 2 is once their video is laid over the first one, as a share of its height."""
        size, al = t2.trace_size or 0.12, self.alignment()
        q = trace_point_at(t2.trace_full or t2.trace, self.src_time(1, tau), follow.BRIDGE)
        if al is None or q is None:
            return size
        at = self.src_time(0, tau), self.src_time(1, tau)
        (_, a), (_, b) = al.map_point(q[0], q[1] - size / 2, *at), al.map_point(q[0], q[1] + size / 2, *at)
        return float(np.clip(abs(b - a), 0.5 * size, 3.0 * size))

    def regions(self, W, H, scale) -> List[QRectF]:
        pr = self.pr
        if pr.mode != MODE_SBS:
            return [QRectF(0, 0, W, H)]
        if pr.layout == LAYOUT_GHOST or self.upright:
            return [QRectF(0, 0, W / 2, H), QRectF(W / 2, 0, W / 2, H)]
        return [QRectF(c.left() * scale, c.top() * scale, c.width() * scale, c.height() * scale)
                for c in self.columns]

    def compose(self, tau: float, frames: List[np.ndarray], scale: float = 1.0, hits=None, selected=None,
                force_end: Optional[bool] = None) -> QImage:
        pr, ex = self.pr, self.pr.export
        sty = self.style()
        out_scale = scale
        if self.upright:                       # the film first, as wide as the upright picture is
            scale *= self.W / self.film[0]
        W, H = even(self.film[0] * scale), even(self.film[1] * scale)
        _, end_action, _ = self.tau_range()
        in_end = tau > end_action if force_end is None else force_end
        tau_draw = min(tau, end_action)
        tracks = self.tracks()

        if pr.mode == MODE_SBS and pr.layout == LAYOUT_GHOST and len(frames) >= 2:
            al = self.alignment()
            if al is not None:          # video 2 warped so its bay lies exactly on video 1's
                f2 = al.warp(frames[1], self.src_time(0, tau_draw), self.src_time(1, tau_draw), (W, H))
            else:
                f2 = self._fit(frames[1], W, H)
            canvas = self._fit(frames[0], W, H)
            t2 = tracks[1]
            if not t2.trace:                                  # not followed yet: all there is to go by is
                canvas = ghost_blend(canvas, f2, sty.shooter(1), ex.ghost_opacity)      # what differs
            else:
                m = self._ghost_track(t2)
                q = trace_point_at(m.trace_full or m.trace, self.src_time(1, tau_draw), follow.BRIDGE)
                if q is not None:
                    canvas = ghost_blend(canvas, f2, sty.shooter(1), ex.ghost_opacity,
                                         (q[0] * W, q[1] * H, self._ghost_tall(t2, tau_draw) * H),
                                         None if al is None else al.empty_bay2(self.src_time(0, tau_draw), (W, H)))
        elif pr.mode == MODE_SBS and len(frames) >= 2:
            canvas = np.zeros((H, W, 3), np.uint8)
            canvas[:] = (12, 10, 8)
            for r, f in zip(self.panels, frames):
                x0, y0 = int(r.left() * scale), int(r.top() * scale)
                pw, ph = min(int(r.width() * scale), W - x0), min(int(r.height() * scale), H - y0)
                canvas[y0:y0 + ph, x0:x0 + pw] = self._fit(f, pw, ph)
        else:
            canvas = self._fit(frames[0], W, H)

        end_t = max(0.0, tau - end_action)
        if retro.on(pr):
            return retro.compose(self, tau, canvas, tracks, in_end, end_t, tau_draw)
        in_s, out_s = ex.end_in_ms / 1000.0, ex.end_out_ms / 1000.0
        hold_s = max(0.0, ex.end_hold)
        if end_t < in_s and in_s > 0:
            phase, prog, leaving = "in", end_t / in_s, False
        elif end_t < in_s + hold_s or out_s <= 0:
            phase, prog, leaving = "hold", 1.0, False
        else:
            phase, prog, leaving = "out", min(1.0, (end_t - in_s - hold_s) / out_s), True
        if force_end:
            phase, prog, leaving = "hold", 1.0, False
        animate = getattr(ex, "end_animate", True)
        eff = (ex.end_in if not leaving else ex.end_out) if animate else "none"
        win_anim = None
        if animate:
            win_anim = 1.0 if force_end else min(1.0, max(0.0, end_t) / 2.2)
        hole_prog = None
        if ex.holes and animate:
            after_in = max(0.0, end_t - in_s)
            hole_prog = 1.0 if ex.holes_ms <= 0 else min(1.0, after_in / (ex.holes_ms / 1000.0))
            if force_end:
                hole_prog = 1.0

        if self.upright:
            if not in_end:
                img = bgr_to_qimage(canvas)
                p = QPainter(img)
                p.setRenderHint(QPainter.Antialiasing)
                self._draw_film(p, sty, W, H, scale, tau_draw, tracks)
                p.end()
                canvas = qimage_to_rgb(img)[:, :, ::-1]
            W, H = even(self.W * out_scale), even(self.H * out_scale)
            canvas = vertical.to_vertical(np.ascontiguousarray(canvas), W, H)
            scale = out_scale

        if in_end and pr.theme.end.background != "video":
            k = 1.0 if (force_end or not animate) else min(1.0, end_t / max(0.12, in_s))
            small = cv2.resize(canvas, (max(2, W // 4), max(2, H // 4)), interpolation=cv2.INTER_AREA)
            small = cv2.GaussianBlur(small, (0, 0), 3)
            blur = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
            dark = cv2.convertScaleAbs(blur, alpha=0.28)
            canvas = cv2.addWeighted(canvas, 1 - k, dark, k, 0)

        img = bgr_to_qimage(canvas)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        if in_end:
            draw_end_screen(p, sty, W, H, tracks, pr.sport, pr.stage_name, prog, eff, leaving, hole_prog,
                            min_shots=getattr(pr, "min_shots", 0), anim=win_anim,
                            dmr_limit=getattr(pr, "dmr_time_limit", 0.0),
                            dmr_factor=getattr(pr, "dmr_time_factor", 1.0),
                            rcs=[self._rc(sty, t, i, 1e9, reg, tracks) for i, (t, reg) in enumerate(
                                zip(tracks, self.regions(W, H, scale)))], hits=hits, selected=selected)
        else:
            if not self.upright:
                self._draw_film(p, sty, W, H, scale, tau_draw, tracks)
            self._draw_over(p, sty, W, H, scale, tau_draw, tracks, hits, selected)
        p.end()
        return img

    def _shooter_point(self, track, src_t, rect: QRectF):
        """Where the shooter is on screen, from the movement trace (None if never tracked)."""
        if not track.trace:
            return None
        q = trace_point_at(list(track.trace), src_t) or (track.trace[0][1], track.trace[0][2])
        return QPointF(rect.left() + q[0] * rect.width(), rect.top() + q[1] * rect.height())

    def _rc(self, sty, t, i, tau, region, tracks) -> RC:
        pr = self.pr
        return RC(sty, t, i, tau, pr.sport, pr.stage_name, pr.export.pulse_ms, region, tracks,
                  min_shots=getattr(pr, "min_shots", 0),
                  match_name=getattr(pr, "match_name", ""), stage_no=getattr(pr, "stage_no", ""),
                  dmr_limit=getattr(pr, "dmr_time_limit", 0.0), dmr_factor=getattr(pr, "dmr_time_factor", 1.0))

    def _intro_prog(self, tau) -> float:
        return min(1.0, max(0.0, (tau - self.tau_range()[0]) / max(0.01, self.pr.export.intro_ms / 1000.0)))

    def _draw_film(self, p, sty, W, H, scale, tau, tracks):
        """What belongs to the bay itself: the paths, and the shooter's intro."""
        pr, ex = self.pr, self.pr.export
        full = QRectF(0, 0, W, H)
        intro_prog = self._intro_prog(tau)
        # a movement trace belongs to a camera looking at the bay, not to a head-cam; side by side
        # can mix the two, so it is decided per shooter
        topdown = [camera_of(pr, t) == CAMERA_TOPDOWN for t in tracks]
        if pr.mode == MODE_TOPDOWN:
            if topdown[0]:
                draw_trace(p, sty, full, tracks[0], self.src_time(0, tau), sty.shooter(0))
        elif pr.mode == MODE_SBS and pr.layout == LAYOUT_GHOST:
            ghost = self._ghost_track(tracks[1]) if topdown[1] else None
            see = max(ex.ghost_opacity, 0.5)
            if ghost is not None:                        # both lines first, then the tags on top
                draw_trace(p, sty, full, ghost, self.src_time(1, tau), sty.shooter(1), see, label_on=False)
            tag = draw_trace(p, sty, full, tracks[0], self.src_time(0, tau), sty.shooter(0)) if topdown[0] else None
            if ghost is not None:
                draw_trace(p, sty, full, ghost, self.src_time(1, tau), sty.shooter(1), above=tag, tag_only=True)
        elif pr.mode == MODE_SBS:
            for i, t in enumerate(tracks):
                r = self.panels[i]
                r = QRectF(r.left() * scale, r.top() * scale, r.width() * scale, r.height() * scale)
                other = 1 - i
                if (pr.cross_trace and topdown[other] and tracks[other].trace
                        and tracks[other].beep_time is not None):
                    off = (t.beep_time or 0) - (tracks[other].beep_time or 0)
                    draw_trace(p, sty, r, tracks[other], self.src_time(i, tau), sty.shooter(other),
                               0.30, off, label_on=False)
                if topdown[i]:
                    draw_trace(p, sty, r, t, self.src_time(i, tau), sty.shooter(i))
        # the shooter intro, over whoever is being tracked
        if ex.intro_marker != "none" and intro_prog < 1.0 and pr.mode != MODE_HUD:
            # over the picture itself: in a panel that is not the whole half of the screen, since the
            # video keeps its shape and sits in the middle of it
            rects = [full, full]
            if pr.mode == MODE_SBS and pr.layout != LAYOUT_GHOST:
                rects = [QRectF(q.left() * scale, q.top() * scale, q.width() * scale, q.height() * scale)
                         for q in self.panels]
            for i, t in enumerate(tracks):
                if not topdown[i]:                  # nothing to put a reticle on in a head-cam clip
                    continue
                reg = rects[min(i, len(rects) - 1)]
                pt = self._shooter_point(t, self.src_time(i, tau), reg)
                if pt is None:
                    pt = QPointF(reg.center().x(), reg.top() + reg.height() * 0.6)
                body = (t.trace_size or 0.14) * reg.height()
                sub = " · ".join(x for x in (t.shooter.club, t.shooter.discipline) if x)
                intro_fx.draw_marker_intro(p, sty, reg, pt.x(), pt.y(), body, sty.shooter(i),
                                           t.shooter.name().upper(), sub, ex.intro_marker, intro_prog)

    def _draw_over(self, p, sty, W, H, scale, tau, tracks, hits=None, selected=None):
        """The overlay: the elements of the theme."""
        pr, ex = self.pr, self.pr.export
        els, intro_prog, whole = pr.theme.elements, self._intro_prog(tau), QRectF(0, 0, W, H)
        two = pr.mode == MODE_SBS and len(tracks) == 2
        gap_box = None
        gap_el = next((e for e in els if e.kind == "gap" and e.enabled), None)
        if two and gap_el is not None:
            gap_box = element_rect(self._rc(sty, tracks[0], 0, tau, whole, tracks),
                                   gap_el, scale_for(whole) * sty.t.scale * gap_el.scale)
        both = self.comparison() if any(e.enabled and e.kind.startswith("cmp_") for e in els) else None
        under = [e for e in els if e.kind == "design"]
        if under:                                          # your own design lies under the figures, whatever the order
            draw_elements(p, self._rc(sty, tracks[0], 0, tau, whole, tracks), under, hits, selected, frame_level=True)
        for i, (t, reg) in enumerate(zip(tracks, self.regions(W, H, scale))):
            rc = self._rc(sty, t, i, tau, reg, tracks)
            rc.intro = (ex.intro_hud, intro_prog)
            if ex.splits_anim and rc.st.last is not None:
                age = (tau - rc.st.last) * 1000
                if 0 <= age < max(1, ex.pulse_ms):
                    rc.split_anim = (ex.intro_hud, age / max(1, ex.pulse_ms))
            rc.gap, rc.cmp = gap_box, both
            draw_elements(p, rc, els, hits, selected)
        if two:
            rc = self._rc(sty, tracks[0], 0, tau, whole, tracks)
            rc.intro, rc.cmp = (ex.intro_hud, intro_prog), both
            draw_elements(p, rc, [e for e in els if e.kind != "design"], hits, selected, frame_level=True)


def upright(pr: Project) -> bool:
    """Whether this is to be an upright video with an overlay laid out for one."""
    return pr.theme.canvas == "9:16" and pr.export.aspect == "9:16" and not retro.on(pr)


def compose_edit_view(track: Track, idx: int, frame: np.ndarray, src_t: float, project: Project,
                      max_w: int = 1280, show_trace=True, hits=None, selected=None) -> QImage:
    """Preview of one source video at its own time, with its overlay (used while editing)."""
    h, w = frame.shape[:2]
    k = min(1.0, max_w / w)
    if retro.on(project):
        return retro.edit_view(project, track, frame, src_t)
    if k < 1:
        frame = cv2.resize(frame, (even(w * k), even(h * k)), interpolation=cv2.INTER_AREA)
    img = bgr_to_qimage(frame)
    sty = Style(project.theme, project.assets)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(0, 0, img.width(), img.height())
    if show_trace and project.mode != MODE_HUD:
        draw_trace(p, sty, r, track, src_t, sty.shooter(idx))
    tau = src_t - track.beep_time if track.beep_time is not None else -1.0
    rc = RC(sty, track, idx, tau, project.sport, project.stage_name, project.export.pulse_ms, r, [track],
            min_shots=getattr(project, "min_shots", 0),
            match_name=getattr(project, "match_name", ""), stage_no=getattr(project, "stage_no", ""),
            dmr_limit=getattr(project, "dmr_time_limit", 0.0),
            dmr_factor=getattr(project, "dmr_time_factor", 1.0))
    if project.theme.canvas != "9:16":          # an overlay for upright video has nowhere to be on a wide one
        under = [e for e in project.theme.elements if e.kind == "design"]
        if under:
            draw_elements(p, rc, under, hits, selected, frame_level=True)
        draw_elements(p, rc, project.theme.elements, hits, selected)
    p.end()
    return img
