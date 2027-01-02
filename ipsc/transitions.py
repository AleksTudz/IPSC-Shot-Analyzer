"""How one part of the match film goes over into the next.

The parts keep their lengths. During a transition the one that is leaving plays on to its last picture and the one that
is arriving stands on its first, and after the join it is the other way round. So nothing on the timeline moves when a
transition is added, the music stays where it was put, and no beep or shot is shown at the wrong moment.

`mix` is the whole of it: two pictures and how far it has come, for the preview and for the film alike.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np

from .i18n import tr as _tr

KINDS = [
    ("none", _tr("None – a straight cut")),
    ("fade", _tr("Crossfade")),
    ("dip", _tr("Through a colour")),
    ("flash", _tr("Flash")),
    ("slide", _tr("Slide – pushes the old one out")),
    ("cover", _tr("Cover – slides in on top")),
    ("wipe", _tr("Wipe")),
    ("iris", _tr("Circle opening")),
    ("zoom", _tr("Zoom through")),
    ("blur", _tr("Blur")),
    ("spin", _tr("Spin")),
    ("blinds", _tr("Blinds")),
]
KIND_KEYS = [k for k, _ in KINDS]
DIRECTIONS = [("left", _tr("Leftwards")), ("right", _tr("Rightwards")), ("up", _tr("Upwards")), ("down", _tr("Downwards"))]
EASES = [("smooth", _tr("Soft start and stop")), ("out", _tr("Fast start, soft stop")), ("linear", _tr("Even")),
         ("punch", _tr("Overshoots a little"))]
# which of the settings mean something for which kind, so that only those are shown
USES = {"none": (), "fade": (), "dip": ("color", "alpha"), "flash": ("color", "alpha"), "slide": ("direction", "size", "alpha"),
        "cover": ("direction", "size", "alpha"), "wipe": ("direction", "size"), "iris": ("size",), "zoom": ("size", "alpha"),
        "blur": ("size",), "spin": ("size", "alpha"), "blinds": ("direction", "size")}


@dataclass
class Join:
    kind: str = "none"
    ms: int = 600
    size: float = 1.0          # how far it moves, zooms or blurs, or how soft the edge is: 1 is as designed
    alpha: float = 1.0         # how solid the arriving picture (or the colour) is
    direction: str = "left"
    color: str = "#000000"
    ease: str = "smooth"
    sound: bool = True         # let the sound go down and up with it

    def on(self) -> bool:
        return self.kind in KIND_KEYS and self.kind != "none" and self.ms > 0


def from_dict(d) -> Join:
    d = d or {}
    j = Join()
    for k, v in d.items():
        if k in Join.__dataclass_fields__ and v is not None:
            try:
                setattr(j, k, type(getattr(j, k))(v))
            except (TypeError, ValueError):
                pass
    if j.kind not in KIND_KEYS:
        j.kind = "none"
    return j


def rgb(color: str, bgr: bool = False) -> Tuple[int, int, int]:
    c = (color or "").lstrip("#")[-6:]
    try:
        v = tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        v = (0, 0, 0)
    if len(v) != 3:
        v = (0, 0, 0)
    return v[::-1] if bgr else v


def solid(w: int, h: int, color: str = "#000000", bgr: bool = False) -> np.ndarray:
    out = np.empty((h, w, 3), np.uint8)
    out[:] = rgb(color, bgr)
    return out


def _eased(k: float, how: str) -> float:
    k = max(0.0, min(1.0, k))
    if how == "linear":
        return k
    if how == "out":
        return 1 - (1 - k) ** 3
    if how == "punch":
        return 1 + 2.4 * (k - 1) ** 3 + 1.4 * (k - 1) ** 2
    return k * k * (3 - 2 * k)


def _blend(a, b, k):
    k = max(0.0, min(1.0, k))
    return a.copy() if k <= 0 else b.copy() if k >= 1 else cv2.addWeighted(a, 1 - k, b, k, 0)


def _moved(img, dx, dy, back):
    """The picture shifted by whole pixels, over `back` where it no longer reaches."""
    h, w = img.shape[:2]
    dx, dy = int(round(dx)), int(round(dy))
    if abs(dx) >= w or abs(dy) >= h:
        return back
    x0, x1, y0, y1 = max(0, dx), min(w, w + dx), max(0, dy), min(h, h + dy)
    back[y0:y1, x0:x1] = img[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return back


def _turned(img, scale, angle=0.0):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D(((w - 1) / 2, (h - 1) / 2), angle, max(0.02, scale))
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _by_mask(a, b, m):
    m = m.astype(np.float32)[:, :, None]
    return (a * (1 - m) + b * m + 0.5).astype(np.uint8)


STEP = {"left": (1, 0), "right": (-1, 0), "up": (0, 1), "down": (0, -1)}      # the side it comes from


def mix(a: np.ndarray, b: np.ndarray, j: Join, k: float, bgr: bool = False) -> np.ndarray:
    """`a` on its way out and `b` on its way in, `k` of the way through. 0 is all a and 1 is all b."""
    if k <= 0 or not j.on():
        return a if k < 0.5 or j.on() else b
    if k >= 1:
        return b
    h, w = b.shape[:2]
    if a.shape != b.shape:
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA)
    e = _eased(k, j.ease)
    size, alpha = max(0.0, min(3.0, j.size)), max(0.0, min(1.0, j.alpha))
    sx, sy = STEP.get(j.direction, STEP["left"])
    seen = alpha + (1 - alpha) * min(1.0, e)                       # how solid the arriving one is by now
    if j.kind == "fade":
        return _blend(a, b, e)
    if j.kind == "dip":
        c = solid(w, h, j.color, bgr)
        return _blend(a, c, 2 * e * alpha) if e < 0.5 else _blend(b, c, 2 * (1 - e) * alpha)
    if j.kind == "flash":
        c = solid(w, h, j.color, bgr)
        return _blend(a if k < 0.5 else b, c, alpha * math.exp(-((k - 0.5) / 0.17) ** 2))
    if j.kind in ("slide", "cover"):
        far = min(1.0, size)
        x, y = sx * w * far * (1 - e), sy * h * far * (1 - e)
        under = _moved(a, -sx * w * far * e, -sy * h * far * e, a.copy()) if j.kind == "slide" else a.copy()
        out = _moved(b, x, y, under.copy())
        # a short way only works if it also fades, or it would appear from nowhere
        return _blend(under, out, min(seen, 1.0 if far >= 1 else e / max(1e-3, 0.15 + 0.85 * far)))
    if j.kind == "wipe":
        soft = 0.005 + 0.18 * size
        ramp = np.linspace(0, 1, w if sx else h, dtype=np.float32)
        if (sx or sy) > 0:
            ramp = 1 - ramp
        m = np.clip((min(1.0, e) * (1 + soft) - ramp) / soft, 0, 1)
        return _by_mask(a, b, np.broadcast_to(m if sx else m[:, None], (h, w)))
    if j.kind == "iris":
        soft = 2 + 0.10 * size * w
        yy, xx = np.ogrid[:h, :w]
        far = np.sqrt((xx - w / 2.0) ** 2 + (yy - h / 2.0) ** 2)
        return _by_mask(a, b, np.clip((min(1.0, e) * (math.hypot(w, h) / 2 + soft) - far) / soft, 0, 1))
    if j.kind in ("zoom", "spin"):
        turn = 90.0 * size if j.kind == "spin" else 0.0
        z = 0.9 * size if j.kind == "zoom" else 0.5
        out = _turned(a, 1 + z * e, -turn * e)
        new = _turned(b, max(0.1, 1 + z * (1 - e) * 0.6), turn * (1 - e))
        return _blend(out, new, min(1.0, e) * alpha + (1 - alpha) * min(1.0, e) ** 2)
    if j.kind == "blur":
        r = 0.03 * size * w * math.sin(math.pi * k)
        small = (max(2, w // 4), max(2, h // 4))
        out = cv2.resize(_blend(a, b, e), small, interpolation=cv2.INTER_AREA)
        out = cv2.GaussianBlur(out, (0, 0), max(0.3, r / 4))
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)
        return _blend(_blend(a, b, e), out, min(1.0, r / 3))
    if j.kind == "blinds":
        n = max(2, int(round(10 / max(0.2, size))))
        ramp = (np.arange(w if sx else h, dtype=np.float32) * n / (w if sx else h)) % 1.0
        if (sx or sy) > 0:
            ramp = 1 - ramp
        m = (ramp <= min(1.0, e)).astype(np.float32)
        return _by_mask(a, b, np.broadcast_to(m if sx else m[:, None], (h, w)))
    return _blend(a, b, e)


def sound_gain(j: Optional[Join], k: float) -> float:
    """How loud it is `k` of the way through: down to nothing in the middle and up again."""
    return abs(2 * k - 1) if j is not None and j.on() and j.sound else 1.0
