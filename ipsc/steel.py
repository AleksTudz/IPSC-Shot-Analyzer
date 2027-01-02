"""Steel that falls, in a head camera video.

A popper or a plate stands still, is hit, and a moment later it lies down or has turned. Nothing else on a range does
that: brass flies past, smoke drifts, the gun moves, and a hole in paper is far too small to be seen. So a small place
that was the same before the shot, is the same afterwards, and isn't the same before as after, was steel, and it was hit.

Places and sizes are parts of the picture's width.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

WIDE = 1280
BEFORE = (0.06, 0.34)               # looked at from this to this long before the shot
SLOWEST = 1.1                       # a popper may take this long to go down after the shot
LEAST, MOST = 0.004, 0.05           # how wide a place has to be changed
CHANGED = 11.0                      # difference in colour, as the eye sees it


@dataclass
class Fall:
    at: float                       # when it had changed, in the video's time
    x: float
    y: float
    w: float
    h: float
    kind: str                       # "popper" or "plate"
    sure: float
    base: float = 0.0               # the picture its place is from


class _Scene:
    """The pictures of a run laid on top of each other, whatever the head did in between."""

    def __init__(self, frames: Callable[[float, float], Sequence[Tuple[float, np.ndarray]]], gun, apart: float = 0.0):
        self.read, self.gun, self.kept, self.apart = frames, gun, {}, apart
        self.labs: Dict[float, np.ndarray] = {}         # the pictures themselves take room, and are soon done with

    def get(self, lo: float, hi: float, pool) -> List[float]:
        got, new = self.read(lo, hi), []
        for t, f in got:
            if round(t, 3) in self.labs or new and t - new[-1][0] < self.apart - 1e-3:
                continue                                # 20 a second say as much as 60, in a third of the time
            new.append((t, f))
        for (t, _), v in zip(new, pool.map(lambda q: self._know(q[1]), new)):
            self.kept[round(t, 3)], self.labs[round(t, 3)] = v[:3], v[3]
        return [t for t in sorted(self.labs) if lo - 1e-3 <= t <= hi + 1e-3]

    def drop(self, before: float):
        for t in [t for t in self.labs if t < before]:
            del self.labs[t]

    def _know(self, f):
        if f.shape[1] != WIDE:
            f = cv2.resize(f, (WIDE, int(round(f.shape[0] * WIDE / f.shape[1]))), interpolation=cv2.INTER_AREA)
        pk = self.gun.peaks(f, 1) if self.gun else []
        g = (pk[0][1], pk[0][2]) if pk and pk[0][0] >= 0.35 else None
        grey = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        m = np.full(grey.shape, 255, np.uint8)
        if g:
            cv2.rectangle(m, (int((g[0] - 0.17) * WIDE), int((g[1] - 0.05) * WIDE)), (int((g[0] + 0.17) * WIDE), grey.shape[0]), 0, -1)
        k, d = cv2.SIFT_create(700, contrastThreshold=0.015).detectAndCompute(grey, m)
        lab = cv2.GaussianBlur(cv2.cvtColor(f, cv2.COLOR_BGR2LAB).astype(np.float32), (0, 0), 1.0)
        return np.float32([q.pt for q in k]), d, g, lab

    def way(self, t: float, base: float, box) -> Optional[np.ndarray]:
        """Where things in the box of picture base are in picture t, as a 2x3 matrix, or None.

        Fitted to what is in the box and round it: a whole range can't be laid on top of itself when the head has moved,
        but what stands at about the same distance can."""
        x0, y0, x1, y1 = box
        p1, d1 = self.kept[base][:2]
        p2, d2 = self.kept[t][:2]
        if d1 is None or d2 is None or len(d2) < 16:
            return None
        for more in (50, 140):
            near = np.flatnonzero((p1[:, 0] > x0 - more) & (p1[:, 0] < x1 + more) & (p1[:, 1] > y0 - more) & (p1[:, 1] < y1 + more))
            if len(near) < 16:
                continue
            pairs = [q[0] for q in cv2.BFMatcher().knnMatch(d1[near], d2, k=2) if len(q) == 2 and q[0].distance < 0.8 * q[1].distance]
            if len(pairs) < 14:
                continue
            M, ok = cv2.estimateAffine2D(p1[near][[m.queryIdx for m in pairs]], p2[[m.trainIdx for m in pairs]], ransacReprojThreshold=1.5,
                                         maxIters=2000)
            if M is not None and ok.sum() >= max(12, 0.35 * len(pairs)) and 0.7 < abs(np.linalg.det(M[:, :2])) < 1.4:
                return M
        return None

    def onto(self, t: float, base: float, box):
        """The box of picture base as it looks in picture t, and where that has anything to show."""
        x0, y0, x1, y1 = box
        if t == base:
            return self.labs[base][y0:y1, x0:x1], np.ones((y1 - y0, x1 - x0), bool)
        M = self.way(t, base, box)
        if M is None:
            return None
        lab, g = self.labs[t], self.kept[t][2]
        M = M @ np.array([[1, 0, x0], [0, 1, y0], [0, 0, 1.0]])
        seen = np.zeros(lab.shape[:2], np.uint8)
        seen[2:-2, 2:-2] = 1
        if g:                                           # the gun and the arms cover what is behind them
            cv2.rectangle(seen, (int((g[0] - GUN[0]) * WIDE), int((g[1] - GUN[1]) * WIDE)), (int((g[0] + GUN[0]) * WIDE), seen.shape[0]), 0, -1)
        size = (x1 - x0, y1 - y0)
        return (cv2.warpAffine(lab, M, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP),
                cv2.warpAffine(seen, M, size, flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP) > 0)


GUN = (0.045, 0.045)                # this far out from its middle the gun covers what is behind it
HANDS = 0.045                       # targets are at least this far above the middle of the gun
AIM = (-0.04, -0.10)                # where targets usually are from the gun, when nothing better is known
ROOM = 0.10                         # looked at this far round there


def _apart(a, b):
    """How unlike two pictures are, place by place. A change of light all over is let alone."""
    d = a - b
    return np.sqrt(((d - np.median(d, axis=(0, 1))) ** 2).sum(2))


def _falls(scene: _Scene, s: float, last: float, aim, room, pool) -> Tuple[Optional[Tuple[float, float]], List[Fall]]:
    """Where the gun was at the shot, and everything near the aim that went down after it."""
    early = scene.get(s - BEFORE[1], s - BEFORE[0], pool)
    late = scene.get(s + 0.10, min(s + SLOWEST, last), pool)
    guns = [(t, scene.kept[t][2]) for t in early if scene.kept[t][2]]
    if len(early) < 3 or len(late) < 3 or not guns:
        return (guns[-1][1] if guns else None), []
    base, g = guns[-1]
    H = scene.labs[base].shape[0]
    cx, cy = (g[0] + aim[0]) * WIDE, (g[1] + aim[1]) * WIDE
    box = (int(max(0, cx - room * WIDE)), int(max(0, cy - room * WIDE)), int(min(WIDE, cx + room * WIDE)), int(min(H, cy + room * WIDE)))
    if box[2] - box[0] < 40 or box[3] - box[1] < 40:
        return g, []
    a = [q for q in pool.map(lambda t: scene.onto(t, base, box), early[-7:]) if q]
    b = [(t, *q) for t, q in zip(late, pool.map(lambda t: scene.onto(t, base, box), late)) if q]
    if len(a) < 3 or len(b) < 3:
        return g, []
    was = np.median(np.stack([q[0] for q in a]), 0)
    shaky = np.median(np.stack([_apart(q[0], was) for q in a]), 0)
    # An edge that is a pixel off looks like a change too. What could be explained that way is taken off.
    lo, hi = cv2.erode(was, np.ones((3, 3))), cv2.dilate(was, np.ones((3, 3)))

    def change(q):
        t, now, seen = q
        now = now - np.median(now - was, axis=(0, 1))
        return t, np.where(seen, np.sqrt((np.maximum(0, np.maximum(lo - now, now - hi)) ** 2).sum(2)), np.nan), now
    diff = [change(q) for q in b]
    lasting, when = np.zeros(was.shape[:2], np.float32), np.zeros(was.shape[:2], np.float32)
    for k in range(len(diff) - 2):
        three = np.nan_to_num(np.stack([d[1] for d in diff[k:k + 3]])).min(0)
        more = three > lasting
        lasting, when = np.where(more, three, lasting), np.where(more, diff[k][0], when)
    lasting = np.where(shaky < 0.5 * lasting, lasting, 0)
    n, lab, stat, _ = cv2.connectedComponentsWithStats((cv2.GaussianBlur(lasting, (0, 0), 0.8) > CHANGED).astype(np.uint8), connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, area = (int(v) for v in stat[k])
        if max(w, h) < LEAST * WIDE or w > MOST * WIDE or h > 2.2 * MOST * WIDE or area < 12 or area < 0.3 * w * h or w < 5 or h > 3.4 * w or w > 3.0 * h:
            continue
        m = lab == k
        ring = (cv2.dilate(m.astype(np.uint8), np.ones((15, 15))) > 0) & ~(cv2.dilate(m.astype(np.uint8), np.ones((5, 5))) > 0)
        t, best = None, 0.0
        for q in range(len(diff) - 1):
            # round it nothing may have changed, or it is the gun, an arm, smoke or a shadow passing
            one, two = (diff[i][1] for i in (q, q + 1))
            if np.isnan(one[m]).mean() > 0.1 or np.isnan(two[m]).mean() > 0.1 or np.isnan(one[ring]).mean() > 0.5:
                continue
            inside, outside = float(np.nanmean(one[m])), float(np.nanpercentile(one[ring], 75))
            if min(inside, np.nanmean(two[m])) > 0.7 * CHANGED and outside < 0.3 * inside:
                t = diff[q][0] if t is None else t
                best = max(best, inside / (outside + 2.0))
        # never down by the hands: what moves there is a thumb
        if t is not None and (y + h / 2 + box[1]) / WIDE < g[1] - HANDS:
            out.append(Fall(t, (x + w / 2 + box[0]) / WIDE, (y + h / 2 + box[1]) / WIDE, w / WIDE, h / WIDE,
                            "popper" if h > 1.45 * w else "plate", best * min(1.0, area / 60) ** 0.5, base))
    out.sort(key=lambda q: -q.sure)
    return g, out[:8]


def look(frames, gun, shots: Sequence[float], lag: float = 0.0, aim=AIM, room: float = ROOM, last: Optional[float] = None,
         progress: Optional[Callable[[float], None]] = None, cancel: Optional[Callable[[], bool]] = None):
    """(for each shot where the gun was and what went down after it, the scene). frames(lo, hi) gives (time, picture) pairs."""
    scene, out = _Scene(frames, gun, 1 / 21), []
    last = shots[-1] + 0.6 if last is None else last
    with ThreadPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) - 1))) as pool:
        for n, s in enumerate(shots):
            if cancel and cancel():
                return [], scene
            if progress:
                progress(n / len(shots))
            out.append(_falls(scene, s - lag, last - lag, aim, room, pool))
            scene.drop(s - lag - 0.1)
    scene.labs = {}
    return out, scene


# ------------------------------------------------------------------ what the targets look like
def outline(kind: str, n: int = 24) -> np.ndarray:
    """The outline of a target standing up straight, from -1 to 1 both ways."""
    if kind == "plate":
        a = np.linspace(0, 2 * np.pi, n, endpoint=False)
        return np.c_[np.cos(a), np.sin(a)]
    if kind == "popper":                                # 85 cm high: a head 30 cm across, on a stem that is a little wider at the foot
        r = 15 / 42.5
        a = np.linspace(np.radians(62), np.radians(-242), n)
        head = np.c_[np.cos(a), np.sin(a) * r - 1 + r]
        return np.vstack([head, [[-0.44, -0.18], [-0.52, 1.0], [0.52, 1.0], [0.44, -0.18]]])
    # paper: 45 by 57 cm, with the corners off
    return np.array([[-0.33, -1], [0.33, -1], [1, -0.45], [1, 0.25], [0.33, 1], [-0.33, 1], [-1, 0.25], [-1, -0.45]], float)


def lay(kind: str, hw: float, hh: float, lean: float = 0.0) -> np.ndarray:
    """The outline in this size. lean: how far the top is to the right of the foot, as a part of its height."""
    q = outline(kind) * [hw, hh]
    return np.c_[q[:, 0] - q[:, 1] * lean, q[:, 1]]


TALL = {"paper": 57 / 45, "plate": 1.0, "popper": 85 / 30}


def fit(img: np.ndarray, spot: Tuple[float, float], kind: str, off: float = 0.012, sizes: Tuple[float, float] = (0.004, 0.045)):
    """The outline of this kind that fits best near a spot: ([x, y, half width, half height], how clearly, its colour
    against what is round it, how far it leans) or None. Places are parts of the picture's width."""
    best, kept = None, {}
    for size in np.geomspace(*sizes, 14):
        k = float(np.clip(9.0 / (size * WIDE), 0.25, 2.0))          # every size is looked at as if it were about as large
        k = 2.0 ** round(np.log2(k))
        far = off + size * TALL[kind] * 1.5 + 6 / WIDE / k
        if (k, round(far, 2)) not in kept:
            far = round(far, 2) + 0.005
            x0, y0 = (max(0, int((q - far) * img.shape[1])) for q in spot)
            part = img[y0:int((spot[1] + far) * img.shape[1]) + 1, x0:int((spot[0] + far) * img.shape[1]) + 1]
            s = WIDE * k / img.shape[1]
            if min(part.shape[:2]) * s < 9:
                continue
            lab = cv2.resize(part, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
            lab = cv2.cvtColor(lab, cv2.COLOR_BGR2LAB).astype(np.float32)
            kept[k, round(far - 0.005, 2)] = lab, lab ** 2, x0 * s, y0 * s
        lab, lab2, ox, oy = kept[k, round(off + size * TALL[kind] * 1.5 + 6 / WIDE / k, 2)]
        px, py, hw = spot[0] * WIDE * k - ox, spot[1] * WIDE * k - oy, size * WIDE * k
        for lean, tilt in (((1.0, 0), (1.0, -0.13), (1.0, 0.13), (0.85, 0), (1.15, 0)) if kind == "popper" else ((0.82, 0), (1.0, 0), (1.2, 0))):
            hh = hw * TALL[kind] * lean
            r = int(np.ceil(max(hw, hh) * 1.35 + 4))
            m = np.zeros((2 * r + 1, 2 * r + 1), np.uint8)
            q = lay(kind, hw, hh, tilt) + r
            cv2.fillPoly(m, [np.round(q * 16).astype(np.int32)], 1, lineType=cv2.LINE_8, shift=4)
            inn = cv2.erode(m, np.ones((3, 3), np.uint8)).astype(np.float32)
            w = max(2, int(round(0.28 * hw)))
            ring = (cv2.dilate(m, np.ones((2 * w + 3, 2 * w + 3), np.uint8)) - cv2.dilate(m, np.ones((3, 3), np.uint8))).astype(np.float32)
            if inn.sum() < 9:
                continue
            f = lambda a, z: cv2.filter2D(a, -1, z / z.sum(), borderType=cv2.BORDER_REPLICATE)     # noqa: E731
            a, b = f(lab, inn), f(lab, ring)
            rough = np.sqrt(np.maximum(0, f(lab2, inn) - a ** 2).sum(2)) + 0.5 * np.sqrt(np.maximum(0, f(lab2, ring) - b ** 2).sum(2))
            good = np.linalg.norm(a - b, axis=2) - 0.8 * rough + 3.0 * np.log(size * WIDE)
            yy, xx = np.ogrid[:good.shape[0], :good.shape[1]]
            good = np.where(np.hypot(xx - px, yy - py) <= off * WIDE * k, good, -1e9)
            _, v, _, (x, y) = cv2.minMaxLoc(good)
            if best is None or v > best[0]:
                at = [round(float(q), 4) for q in ((x + ox) / WIDE / k, (y + oy) / WIDE / k, size, hh / WIDE / k)]
                best = v, at, [round(float(q), 1) for q in (*(a[y, x] - b[y, x]), a[y, x][1], a[y, x][2])], tilt
    if best is None or best[0] < -100:
        return None
    return best[1], float(best[0]), best[2], best[3]


def what(img, spot, off: float, kinds=("paper", "popper", "plate"), sizes=(0.004, 0.03)):
    """The target that stands out the most near a spot: (kind, *as fit) or None."""
    got = {k: fit(img, spot, k, off, sizes) for k in kinds}
    got = {k: v for k, v in got.items() if v}
    if not got:
        return None
    # the middle of a popper is well below its head, so it is judged by the nearest part of it
    k = max(got, key=lambda q: got[q][1])
    if k != "popper" and "popper" in got:
        # a plate fits the head of a popper just as well. But then a popper fits nearly as well too, and it never does on a plate
        p, o = got["popper"], got[k]
        head = (p[0][0] + 0.6 * p[0][3] * p[3], p[0][1] - 0.62 * p[0][3])
        if p[1] > 0.62 * o[1] and np.hypot(head[0] - o[0][0], head[1] - o[0][1]) < 1.3 * max(o[0][2], p[0][2]) and p[0][2] < 1.7 * o[0][2]:
            k = "popper"
    if k == "plate" and "paper" in got and got["paper"][1] > got["plate"][1] - 3:
        k = "paper"                                     # an octagon and a circle are much alike, and most targets are paper
    return (k, *got[k])
