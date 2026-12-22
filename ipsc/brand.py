"""A club's own mark on the overlay.

S:t Eskils Skyttar supplied their wordmark and their gripen as vectors, so when a shooter
is entered under that club the plate uses them: the club line becomes the wordmark in its
own lettering, and the gripen sits in the name frame beside the shooter.

Both are drawn from the vectors at whatever size the plate needs rather than from a
bitmap, so they stay sharp at 4K and in a vertical Instagram export alike.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, Optional, Tuple

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

def _asset(name: str) -> str:
    """Where the vectors live, from a checkout or out of a frozen build.

    The same search the icon uses: a packaged build unpacks its data into _MEIPASS or
    beside the executable, a checkout keeps it next to the package.
    """
    roots = [getattr(sys, "_MEIPASS", ""),
             os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv else "",
             os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    for root in [r for r in roots if r]:
        p = os.path.join(root, "assets", name)
        if os.path.exists(p):
            return p
    return os.path.join(roots[-1], "assets", name)


WORDMARK = _asset("eskils_wordmark.svg")
GRIPEN = _asset("eskils_gripen.svg")

_cache: Dict[Tuple[str, int, int, bool], QImage] = {}


def _norm(s: str) -> str:
    """Fold a club name to something comparable: case, spacing and the colon all vary."""
    return re.sub(r"[^a-z0-9]+", "", (s or "").casefold())


ESKILS = _norm("S:t Eskils Skyttar")


def is_eskils(club: str) -> bool:
    """True for "S:t Eskils Skyttar" however it is typed - St, S:T, extra spaces."""
    return bool(club) and _norm(club) == ESKILS


def _ink_box(r: QSvgRenderer, vb: QRectF) -> Optional[QRectF]:
    """Which part of the page is actually drawn on, in the document's own units.

    Both files put a small mark on a big empty page - the wordmark is 42 units tall on a
    792 unit page. Rendering the page and cropping afterwards therefore throws away almost
    all the resolution: the lettering lands about nine pixels tall and is then scaled up.
    Finding the box first lets the second pass draw only the mark, at full size.
    """
    import numpy as np
    h = 400
    w = max(2, int(h * vb.width() / max(1e-6, vb.height())))
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, w, h))
    p.end()
    img = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    a = a[:, :img.width(), :]
    ink = a[..., 3] > 8
    if not ink.any():
        return None
    ys, xs = np.where(ink)
    sx, sy = vb.width() / w, vb.height() / h
    pad = 1.0
    x0 = vb.x() + xs.min() * sx - pad
    y0 = vb.y() + ys.min() * sy - pad
    return QRectF(x0, y0, (xs.max() - xs.min() + 1) * sx + 2 * pad,
                  (ys.max() - ys.min() + 1) * sy + 2 * pad)


def _render(path: str, height: int, white: bool, color: Optional[QColor],
            outline: bool = True) -> Optional[QImage]:
    """The vector at a given height, drawn at full resolution from its own ink box."""
    if height < 2 or not os.path.exists(path):
        return None
    key = (path, int(height), color.rgba() if color else 0, bool(white) + 2 * bool(outline))
    if key in _cache:
        return _cache[key]
    r = QSvgRenderer(path)
    if not r.isValid():
        return None
    vb = r.viewBoxF()
    if vb.height() <= 0:
        return None
    box = _ink_box(r, vb) or vb
    r.setViewBox(box)                      # draw the mark alone, filling the picture

    import numpy as np
    ss = 4                                 # supersample, then come down with smoothing
    big_h = max(int(height * ss), 64)
    big_w = max(2, int(round(big_h * box.width() / max(1e-6, box.height()))))
    img = QImage(big_w, big_h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    r.render(p, QRectF(0, 0, big_w, big_h))
    p.end()

    img = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    a = a[:, :img.width(), :].copy()       # the view dies with the image
    b, g, rr, al = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    if white:
        # The gripen comes as black art on a white page. Its ink is what we want, in white,
        # so the page falls away and the darkness becomes the opacity.
        lum = (0.299 * rr + 0.587 * g + 0.114 * b).astype(np.float32)
        a8 = (np.clip(255.0 - lum, 0, 255) * (al.astype(np.float32) / 255.0)).astype(np.uint8)
        v = np.where(a8 > 0, 255, 0).astype(np.uint8)
        if outline:
            # A thin dark edge, because the frame it sits in is gold and white on gold
            # barely reads. It is grown from the shape itself, so it follows every feather
            # and claw rather than boxing the bird in.
            import cv2 as _cv
            k = max(3, int(round(big_h / 150)) * 2 + 1)
            grown = _cv.dilate(a8, np.ones((k, k), np.uint8))
            edge = np.clip(grown.astype(np.int16) - a8.astype(np.int16), 0, 255).astype(np.uint8)
            out = np.dstack([v, v, v, np.maximum(a8, edge)])
        else:
            out = np.dstack([v, v, v, a8])
    else:
        col = color or QColor(255, 255, 255)
        out = np.dstack([np.full_like(b, col.blue()), np.full_like(g, col.green()),
                         np.full_like(rr, col.red()), al])
    ink = out[..., 3] > 8
    if not ink.any():
        return None
    ys, xs = np.where(ink)
    out = np.ascontiguousarray(out[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    crop = QImage(out.data, out.shape[1], out.shape[0], out.shape[1] * 4,
                  QImage.Format_ARGB32).copy()
    w = max(1, int(round(crop.width() * height / max(1, crop.height()))))
    final = crop.scaled(w, int(height), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    _cache[key] = final
    return final


def wordmark(height: int, color: QColor) -> Optional[QImage]:
    """The club's name in its own lettering, in the colour the plate uses for the club."""
    return _render(WORDMARK, height, white=False, color=color)


def gripen(height: int, outline: bool = True) -> Optional[QImage]:
    """The gripen in white.

    With `outline` it carries a thin dark rim, which it needs inside the gold name frame
    where plain white barely reads. On the dark panel beside the club name it does not,
    and is cleaner without.
    """
    return _render(GRIPEN, height, white=True, color=None, outline=outline)
