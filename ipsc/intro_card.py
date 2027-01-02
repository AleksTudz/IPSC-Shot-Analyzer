"""The match's title card, drawn once and used everywhere.

This used to be drawn twice: the export rendered it with the theme's font through Qt, and the
preview drew it with OpenCV's built-in Hershey font. The two never matched, so the preview lied
about where the words would land - which is fine until someone wants to place them exactly, and
then it is the whole problem.

So there is one renderer here, and both callers use it. The preview is the same picture at a
smaller size, animations and all, which means scrubbing across the card actually shows the
animation rather than a still approximation of it.

Everything is a pure function of `prog`, 0 at the first frame and 1 at the last, so a given moment
always draws the same way.
"""
from __future__ import annotations

import math
import os
from typing import Optional, Tuple

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap

from .i18n import tr as _tr

# How the words arrive and leave. These are the ones an editor gives you by default, under the
# names people expect from one.
TEXT_ANIMS = [
    ("fade", _tr("Fade")),
    ("slide_up", _tr("Slide up")),
    ("slide_down", _tr("Slide down")),
    ("slide_left", _tr("Slide from left")),
    ("slide_right", _tr("Slide from right")),
    ("zoom_in", _tr("Zoom in")),
    ("zoom_out", _tr("Zoom out")),
    ("pop", _tr("Pop")),
    ("typewriter", _tr("Typewriter")),
    ("blur", _tr("Blur in")),
    ("wipe", _tr("Wipe")),
    ("none", _tr("None")),
]

IMAGE_ANIMS = [
    ("none", _tr("Still")),
    ("zoom_in", _tr("Slow zoom in")),
    ("zoom_out", _tr("Slow zoom out")),
    ("pan_left", _tr("Pan left")),
    ("pan_right", _tr("Pan right")),
    ("pan_up", _tr("Pan up")),
    ("pan_down", _tr("Pan down")),
]

IMAGE_FITS = [("cover", _tr("Crop to fill")), ("contain", _tr("Fit inside")), ("stretch", _tr("Stretch")),
              ("manual", _tr("Position by hand"))]

FONTS = [("", _tr("Theme font")), ("Barlow Condensed", "Barlow Condensed"),
         ("Arial", "Arial"), ("Georgia", "Georgia"), ("Courier New", "Courier New"),
         ("Impact", "Impact"), ("Verdana", "Verdana")]


def _ease(t: float) -> float:
    """Slow at both ends, the way an editor's default easing behaves."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _phase(prog: float, inp: float, outp: float) -> Tuple[float, bool]:
    """How far through arriving (or leaving) we are, and which of the two it is."""
    prog = max(0.0, min(1.0, prog))
    if prog < inp:
        return _ease(prog / max(1e-6, inp)), True
    if prog > 1.0 - outp:
        return _ease((1.0 - prog) / max(1e-6, outp)), False
    return 1.0, True


def _anim_offset(kind: str, k: float, w: float, h: float, arriving: bool):
    """(dx, dy, scale, opacity, clip) for an animation that is `k` of the way done."""
    back = 1.0 - k
    if kind == "slide_up":
        return 0.0, back * h * 0.12, 1.0, k, 1.0
    if kind == "slide_down":
        return 0.0, -back * h * 0.12, 1.0, k, 1.0
    if kind == "slide_left":
        return -back * w * 0.18, 0.0, 1.0, k, 1.0
    if kind == "slide_right":
        return back * w * 0.18, 0.0, 1.0, k, 1.0
    if kind == "zoom_in":
        return 0.0, 0.0, 0.72 + 0.28 * k, k, 1.0
    if kind == "zoom_out":
        return 0.0, 0.0, 1.35 - 0.35 * k, k, 1.0
    if kind == "pop":
        # overshoot slightly on the way in, which is what makes a pop read as a pop
        s = 1.0 + 0.18 * math.sin(math.pi * k) if arriving else 1.0
        return 0.0, 0.0, s * (0.6 + 0.4 * k), k, 1.0
    if kind == "wipe":
        return 0.0, 0.0, 1.0, 1.0, k
    if kind == "typewriter":
        # types itself on the way in, then fades on the way out - it has nothing to untype, and
        # cutting straight to black at the end looks like a mistake
        return 0.0, 0.0, 1.0, 1.0 if arriving else k, 1.0
    if kind == "blur":
        return 0.0, 0.0, 1.0, k, 1.0
    if kind == "none":
        return 0.0, 0.0, 1.0, 1.0, 1.0
    return 0.0, 0.0, 1.0, k, 1.0            # fade


def _image_transform(kind: str, prog: float, w: int, h: int, scale: float):
    """Where the picture sits this frame: (x, y, width, height)."""
    over = 1.08 if kind.startswith(("zoom", "pan")) else 1.0
    s = max(0.05, float(scale or 1.0)) * over
    if kind == "zoom_in":
        s *= 1.0 + 0.10 * prog
    elif kind == "zoom_out":
        s *= 1.10 - 0.10 * prog
    iw, ih = w * s, h * s
    x, y = (w - iw) / 2, (h - ih) / 2
    travel = 0.5
    if kind == "pan_left":
        x += (iw - w) * (0.5 - travel * (prog - 0.5))
        x = (w - iw) / 2 + (iw - w) * 0.5 * (0.5 - prog)
    elif kind == "pan_right":
        x = (w - iw) / 2 - (iw - w) * 0.5 * (0.5 - prog)
    elif kind == "pan_up":
        y = (h - ih) / 2 + (ih - h) * 0.5 * (0.5 - prog)
    elif kind == "pan_down":
        y = (h - ih) / 2 - (ih - h) * 0.5 * (0.5 - prog)
    return x, y, iw, ih


def place(src_w: int, src_h: int, w: int, h: int, fit: str,
          scale: float = 1.0, ax: float = 0.5, ay: float = 0.5):
    """Where a picture of this size lands on a frame of that size: (x, y, width, height).

    Separate from the drawing so the same arithmetic answers "how will this look" for a
    preview, and so it can be tested without painting anything. `ax` and `ay` choose which
    part survives when the picture is wider or taller than the frame: 0.5 keeps the middle,
    0 the left or top edge, 1 the right or bottom.
    """
    if src_w <= 0 or src_h <= 0:
        return 0.0, 0.0, float(w), float(h)
    s = max(0.05, float(scale or 1.0))
    if fit == "stretch":
        iw, ih = w * s, h * s
    else:
        cover = fit != "contain"
        k = max(w / src_w, h / src_h) if cover else min(w / src_w, h / src_h)
        iw, ih = src_w * k * s, src_h * k * s
    # the overflow is what there is to choose from; with none, the picture is centred
    x = -(iw - w) * max(0.0, min(1.0, ax)) if iw > w else (w - iw) / 2
    y = -(ih - h) * max(0.0, min(1.0, ay)) if ih > h else (h - ih) / 2
    return x, y, iw, ih


def _get(intro, name, default):
    v = getattr(intro, name, default)
    return default if v is None else v


def _from_film(frame: np.ndarray) -> QImage:
    """A picture out of the film, soft enough to read words on."""
    k = 480.0 / max(1, frame.shape[1])
    small = cv2.resize(frame, (480, max(2, int(frame.shape[0] * k))), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), 5)[:, :, ::-1].copy()
    return QImage(small.data, small.shape[1], small.shape[0], small.strides[0], QImage.Format_RGB888).copy()


def render(intro, w: int, h: int, prog: float = 1.0, style=None, back: Optional[np.ndarray] = None) -> QImage:
    """One frame of a card. `prog` runs 0 to 1 across its whole time on screen. `back` (BGR) is a picture from the film
    to put behind the words instead of the card's own."""
    if style is None:
        from .overlay import Style
        from .theme import default_theme
        style = Style(default_theme(), {})
    from .overlay import draw_text

    s = w / 1920.0 if w >= h else w / 1250.0         # upright: the words may take more of the width
    img = QImage(w, h, QImage.Format.Format_RGB888)
    img.fill(QColor(8, 11, 15))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)

    # --- the picture ---------------------------------------------------
    path = _get(intro, "image", "") if _get(intro, "image_from", "") != "none" else ""
    if back is not None or path and os.path.exists(path):
        src = _from_film(back) if back is not None else QImage(path)
        if not src.isNull():
            fit = _get(intro, "image_fit", "cover")
            kind = _get(intro, "image_anim", "none")
            ax, ay = float(_get(intro, "image_x", 0.5)), float(_get(intro, "image_y", 0.5))
            x, y, iw, ih = place(src.width(), src.height(), w, h, fit,
                                 float(_get(intro, "image_scale", 1.0)), ax, ay)
            if kind != "none":
                # The animation enlarges the picture and slides it about; the placement decides
                # which part of it is on screen. Feeding the animation's zoom back through
                # place() keeps that anchor as the picture grows - scaling the already-placed
                # box instead would pin its top-left corner and drift the zoom into it.
                ox, oy, ow, oh = _image_transform(kind, max(0.0, min(1.0, prog)), w, h, 1.0)
                x, y, iw, ih = place(src.width(), src.height(), w, h, fit,
                                     float(_get(intro, "image_scale", 1.0)) * (ow / max(1.0, w)),
                                     ax, ay)
                x += (ox + ow / 2) - w / 2
                y += (oy + oh / 2) - h / 2
            scaled = src.scaled(max(2, int(iw)), max(2, int(ih)),
                                Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p.drawImage(QPointF(x, y), scaled)
            dim = float(_get(intro, "image_dim", 0.45))
            if dim > 0:
                p.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, int(255 * max(0.0, min(1.0, dim)))))

    # --- the words -------------------------------------------------------
    anim = _get(intro, "text_anim", "fade")
    secs = max(0.2, float(_get(intro, "seconds", 4.0)))
    share = min(0.45, max(0.02, float(_get(intro, "anim_ms", 700)) / 1000.0 / secs))
    k, arriving = _phase(prog, share, share)
    dx, dy, sc, alpha, clip = _anim_offset(anim, k, w, h, arriving)
    family = _get(intro, "font", "")

    def line(text, cx, cy, px, weight, colour):
        if not text:
            return
        if anim == "typewriter" and arriving:
            n = max(0, int(round(len(text) * k)))
            text = text[:n]
            if not text:
                return
        f = style.font(px * s, weight, spacing=(px * 0.05) * s)
        if family:
            f = QFont(f)
            f.setFamily(family)
        p.save()
        p.setOpacity(max(0.0, min(1.0, alpha)))
        if clip < 1.0:
            p.setClipRect(QRectF(0, 0, w * clip, h))
        p.translate(cx * w + dx, cy * h + dy)
        if abs(sc - 1.0) > 1e-3:
            p.scale(sc, sc)
        align = _get(intro, "text_align", "center")
        flag = Qt.AlignHCenter if align == "center" else (Qt.AlignLeft if align == "left" else Qt.AlignRight)
        draw_text(p, 0, 0, text.upper(), f, colour, flag)
        p.restore()

    line(_get(intro, "title", ""), float(_get(intro, "title_x", 0.5)), float(_get(intro, "title_y", 0.40)),
         96 * float(_get(intro, "title_size", 1.0)), "xb", style.col("text"))
    line(_get(intro, "subtitle", ""), float(_get(intro, "sub_x", 0.5)), float(_get(intro, "sub_y", 0.53)),
         42 * float(_get(intro, "sub_size", 1.0)), "sb", style.col("label"))

    _logos(p, intro, w, h, prog)
    p.end()
    return img


def logo_row(intro, w: int, h: int):
    """Where each logo goes: [(path, x, y, width, height)], laid out across the card.

    They are laid out rather than placed one by one, because a sponsor row is what people
    actually want and nobody wants to position eleven logos by hand. Each keeps its own
    shape - a wide wordmark stays wide, a round badge stays round - so the row is sized by
    height and the widths fall out of that.
    """
    paths = [q for q in (_get(intro, "logos", []) or []) if q and os.path.exists(q)]
    if not paths:
        return []
    lh = max(8.0, float(_get(intro, "logo_h", 0.11)) * h)
    gap = max(0.0, float(_get(intro, "logo_gap", 0.025)) * w)
    sizes = []
    for q in paths:
        im = QImage(q)
        if im.isNull() or im.height() <= 0:
            continue
        sizes.append((q, max(8.0, lh * im.width() / im.height()), lh))
    if not sizes:
        return []
    total = sum(iw for _q, iw, _ih in sizes) + gap * (len(sizes) - 1)
    if total > w * 0.92:                       # too many to fit: shrink the row to suit
        k = (w * 0.92) / total
        sizes = [(q, iw * k, ih * k) for q, iw, ih in sizes]
        gap *= k
        total = w * 0.92
    x = (w - total) / 2.0
    cy = float(_get(intro, "logo_y", 0.86)) * h
    out = []
    for q, iw, ih in sizes:
        out.append((q, x, cy - ih / 2.0, iw, ih))
        x += iw + gap
    return out


def _logos(p: QPainter, intro, w: int, h: int, prog: float):
    row = logo_row(intro, w, h)
    if not row:
        return
    secs = max(0.2, float(_get(intro, "seconds", 4.0)))
    share = min(0.45, max(0.02, float(_get(intro, "anim_ms", 700)) / 1000.0 / secs))
    k, arriving = _phase(prog, share, share)
    dx, dy, sc, alpha, clip = _anim_offset(_get(intro, "logo_anim", "fade"), k, w, h, arriving)
    top = min(y for _q, _x, y, _iw, ih in row)
    bot = max(y + ih for _q, _x, y, _iw, ih in row)
    p.save()
    p.setOpacity(max(0.0, min(1.0, alpha)))
    if clip < 1.0:
        p.setClipRect(QRectF(0, 0, w * clip, h))
    p.translate(dx, dy)
    if _get(intro, "logo_band", True):
        pad = (bot - top) * 0.35
        p.fillRect(QRectF(0, top - pad, w, (bot - top) + pad * 2), QColor(0, 0, 0, 140))
    for q, x, y, iw, ih in row:
        src = QImage(q)
        if src.isNull():
            continue
        p.drawImage(QRectF(x, y, iw, ih), src)
    p.restore()


def render_bgr(intro, w: int, h: int, prog: float = 1.0, style=None, back=None) -> np.ndarray:
    """The same frame as a BGR array, for the preview and for piping to ffmpeg."""
    img = render(intro, w, h, prog, style, back)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 3].reshape(img.height(), img.width(), 3)[:, :, ::-1].copy()
