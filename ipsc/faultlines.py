"""Finding the fault lines, which are always red.

A competitor is always inside the fault lines, so they are the hardest constraint the tracker
has - but only if someone draws them. They are also, on every stage, marked in red or reddish:
tape, rope or painted battens, the material does not matter. So they can usually be found
instead of drawn, and the drawing left as the correction when the guess is wrong.

The shape wanted is the corridor the shooter walks, which is concave - it bends round bays and
berms - so a convex hull is no good: on the clip this was built against, a hull of the tape
swallowed the spoil heap the trace was being lost to. A band grown around the markings keeps
the bend, and the heap stays outside it.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import cv2
import numpy as np

# Red sits at both ends of the hue circle. Saturation and value are kept low enough to catch
# weathered tape and battens in shade, high enough to ignore brown gravel and bare earth.
#
# The useful window is narrower than it looks. Swept on the T. Asplind stage: at saturation 85
# the reddish gravel joins in and the suggested area grows over the spoil heap the trace was
# being lost to; at 110 the markings themselves start dropping out and the shooter ends up
# outside his own stage. 90 is the generous end of what works, chosen deliberately - an area
# slightly too big only weakens the constraint, whereas one slightly too small leaves the
# tracker no candidates at all. Tuned on one stage; the drawing tool is the fallback.
LO1, HI1 = (0, 90, 70), (10, 255, 255)
LO2, HI2 = (170, 90, 70), (180, 255, 255)

MIN_RED = 400           # fewer red pixels than this and there is nothing to go on
BAND = 0.021            # how far either side of the markings to reach, as a fraction of width


MIN_RUN = 12            # a marking is a run of pixels; anything smaller is sensor speckle


def regions_of(v, min_pts: int = 3) -> List[List[Tuple[float, float]]]:
    """Whatever is stored, as a list of regions.

    A stage can have more than one place a competitor may stand - two shooting boxes either
    side of a wall, a corridor that forks - so the area is a list of them. Earlier stages
    stored a single polygon, and a hand-written one may be either, so both shapes are read.

    `min_pts` is 3 for a region, which needs an inside, and 2 for a walked path, which does
    not: a straight run between two points is a perfectly good path, and defaulting to 3
    silently discarded those.
    """
    if not v:
        return []
    head = v[0]
    flat = (isinstance(head, (list, tuple)) and len(head) == 2
            and all(isinstance(c, (int, float)) for c in head))
    polys = [v] if flat else list(v)
    out = []
    for poly in polys:
        pts = [(float(a), float(b)) for a, b in poly]
        if len(pts) >= min_pts:
            out.append(pts)
    return out


def red_mask(frame: np.ndarray) -> np.ndarray:
    """Red pixels that belong to a marking, rather than specks of colour noise.

    Dropping the specks matters more than it sounds: they are scattered evenly over the whole
    picture, so once the mask is grown into a band they merge into one blob covering the
    frame, and the suggested area becomes "everywhere" - which is no constraint at all.

    Done by discarding small components rather than by an opening. An opening was the first
    attempt and it quietly ate the markings themselves: tape photographs thin, and on the
    stage this was built against a 3x3 open removed over half of it, shrinking the suggested
    area until the shooter stood outside his own stage.
    """
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, LO1, HI1) | cv2.inRange(hsv, LO2, HI2)
    n, lbl, st, _cen = cv2.connectedComponentsWithStats((m > 0).astype(np.uint8), 8)
    keep = np.zeros_like(m)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] >= MIN_RUN:
            keep[lbl == i] = 255
    return cv2.morphologyEx(keep, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))


def detect(frame: np.ndarray, band: float = BAND) -> Optional[List[Tuple[float, float]]]:
    """The shooting area as normalised corners, or None when the markings cannot be made out.

    Returns a suggestion, never a verdict: the caller shows it and lets the person redraw it.
    """
    if frame is None or frame.size == 0:
        return None
    h, w = frame.shape[:2]
    m = red_mask(frame)
    if int((m > 0).sum()) < MIN_RED:
        return None
    pad = max(9, int(band * w)) | 1
    grown = cv2.dilate(m, np.ones((pad, pad), np.uint8))
    grown = cv2.morphologyEx(grown, cv2.MORPH_CLOSE, np.ones((pad * 2 | 1, pad * 2 | 1), np.uint8))
    cnts, _ = cv2.findContours(grown, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    # the stage, not a stray red jacket or a logo in the corner
    c = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(c) < 0.01 * w * h:
        return None
    poly = cv2.approxPolyDP(c, 0.012 * cv2.arcLength(c, True), True)
    if len(poly) < 3:
        return None
    return [(float(p[0][0]) / w, float(p[0][1]) / h) for p in poly]
