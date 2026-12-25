"""Reframe a landscape output into a vertical one, for Instagram and the like.

A stage video is shot wide, and a Reel is 9:16. Cropping to the middle would throw away the sides of
the bay, which is where half the run happens, so the clip is fitted across the full width instead and
the space above and below is filled with a blurred, darkened blow-up of the same frame. That reads as
deliberate rather than as black bars, and it keeps every pixel of the action.

Everything here works on BGR uint8 arrays through OpenCV: at 1080x1920, 30 fps, a numpy-float version
of this costs more per frame than the encoder does.
"""
from __future__ import annotations

from typing import Tuple

import cv2
import numpy as np

# Instagram recommends 1080x1920 for Reels and Stories and accepts down to 720 px.
REEL_W, REEL_H = 1080, 1920


def fit_box(src_w: int, src_h: int, out_w: int = REEL_W, out_h: int = REEL_H) -> Tuple[int, int, int, int]:
    """Where the source frame sits on the vertical canvas: (x, y, w, h), full width where it can be."""
    if src_w <= 0 or src_h <= 0:
        return 0, 0, out_w, out_h
    w = out_w
    h = max(2, int(round(w * src_h / src_w)))
    if h > out_h:                      # a source taller than 9:16 fits by height instead
        h = out_h
        w = max(2, int(round(h * src_w / src_h)))
    return (out_w - w) // 2, (out_h - h) // 2, w, h


def to_vertical(frame: np.ndarray, out_w: int = REEL_W, out_h: int = REEL_H,
                dim: float = 0.45, blur: int = 0) -> np.ndarray:
    """One landscape frame on a vertical canvas, over a blurred blow-up of itself.

    `dim` darkens the backdrop so the clip itself stays the brightest thing in the frame. The three
    colours are all treated alike, so it takes RGB as happily as BGR.
    """
    if frame is None or frame.size == 0:
        return np.zeros((out_h, out_w, 3), np.uint8)
    sh, sw = frame.shape[:2]
    x, y, w, h = fit_box(sw, sh, out_w, out_h)

    # backdrop: cover the whole canvas, blurred small and scaled up - a wide blur at full size costs
    # far more than it shows
    cover = max(out_w / sw, out_h / sh)
    bw, bh = max(2, int(sw * cover)), max(2, int(sh * cover))
    small_w, small_h = max(2, bw // 8), max(2, bh // 8)
    bg = cv2.resize(frame, (small_w, small_h), interpolation=cv2.INTER_AREA)
    k = blur or max(3, (small_w // 12) | 1)
    bg = cv2.GaussianBlur(bg, (k, k), 0)
    # Darkened while it is still small, and only the part that shows is scaled up: most of the
    # blow-up lies outside the canvas, and filling that in was half the time of a vertical export.
    bg = cv2.convertScaleAbs(bg, alpha=dim)
    fx, fy = small_w / bw, small_h / bh
    ox, oy = (bw - out_w) / 2, (bh - out_h) / 2
    canvas = cv2.warpAffine(bg, np.float64([[fx, 0, (ox + 0.5) * fx - 0.5], [0, fy, (oy + 0.5) * fy - 0.5]]),
                            (out_w, out_h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                            borderMode=cv2.BORDER_REPLICATE)

    fitted = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA if w < sw else cv2.INTER_LINEAR)
    canvas[y:y + h, x:x + w] = fitted
    # a thin line where the clip meets the backdrop, so the join looks intended
    if y > 1:
        cv2.line(canvas, (x, y - 1), (x + w - 1, y - 1), (90, 90, 90), 1)
        cv2.line(canvas, (x, y + h), (x + w - 1, y + h), (90, 90, 90), 1)
    return canvas
