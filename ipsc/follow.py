"""Follow the shooter in top-down footage, and admit it when they are lost.

The tracker is OpenCV's CSRT, which learns a picture of what is in the box and follows that
picture. On the reference drone clip, marked by eye once a second and started from ten
different moments, the colour-and-motion tracker in box_track.py stayed on the shooter from one
moment in ten; it hopped between the shooter, the RO and the gravel from the rest.

CSRT fails in one way only: a sprint leaves it behind, and it then sits quietly on the ground
the shooter left, or is picked up by the RO walking past. Both can be recognised:

  * bare ground looks like the empty scene, which is the median of the clip;
  * somebody else is made of different colours than the shooter was in the box.

When either has gone on for half a second the shooter is lost *from the moment it began*. The
tracker then looks once for a person of the right colours within running distance, and if there
is none it stops. The caller gets a gap, not a guess.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import cv2
import numpy as np

from . import applog, faultlines
from .media import iter_frames, probe

WORK_W = 1440
FPS = 24.0
CHUNK = 3.0             # seconds decoded at a time: a whole clip at this size is gigabytes
EMPTY = 0.10            # less of the box than this differs from the empty scene: nobody there
UNLIKE = 0.40           # colour similarity to the shooter below this is somebody else
LOST_S = 0.5            # this long without them is lost, not a glitch
BY = "follow"            # Track.trace_by for traces made here, whose gaps are real
GAP = 0.30              # samples further apart than this are a gap, not a step
SPRINT = 0.42           # furthest anyone moves in a second, as a share of the frame width


def available() -> bool:
    return hasattr(cv2, "TrackerCSRT_create")


def merge(old, old_by: str, new):
    """The trace after another box was drawn.

    A second box is usually drawn to fill a gap, so what the first one found is kept wherever
    the new pass did not reach. The new pass wins wherever it did: it is the correction. A trace
    from any other tracker is replaced, since there is no telling which parts of it are true.
    """
    if old_by != BY or not old or not new:
        return list(new)
    a, b = new[0][0], new[-1][0]
    inside = breaks(new)
    kept = [q for q in old if q[0] < a - 1e-3 or q[0] > b + 1e-3
            or any(g0 < q[0] < g1 for g0, g1 in inside)]
    return sorted(kept + list(new))


def breaks(trace) -> List[Tuple[float, float]]:
    """Where the line has to stop and start again: from, to."""
    return [(p[0], q[0]) for p, q in zip(trace, trace[1:]) if q[0] - p[0] > GAP]


def _frames(path, a, b, src_fps):
    return [(t, f.copy()) for t, f in iter_frames(path, a, b, width=WORK_W, fps=FPS, src_fps=src_fps)]


def _forward(path, t0, hi, src_fps):
    a = t0
    while a < hi - 1e-6:
        b = min(hi, a + CHUNK)
        for t, f in _frames(path, a, b, src_fps):
            if t < b - 1e-6 or b >= hi:
                yield t, f
        a = b


def _backward(path, t0, lo, src_fps):
    b = t0
    while b > lo + 1e-6:
        a = max(lo, b - CHUNK)
        for t, f in reversed(_frames(path, a, b, src_fps)):
            if t < b - 1e-6:
                yield t, f
        b = a


class _Scene:
    """The stage with nobody on it, and what stands out from it."""

    def __init__(self, samples):
        self.bg = np.median(np.stack(samples), axis=0).astype(np.uint8)
        self.h, self.w = self.bg.shape[:2]
        self.m = int(0.012 * self.w)            # the drone drifts this much over a run

    def stands_out(self, f, r) -> Tuple[np.ndarray, np.ndarray]:
        m = self.m
        x, y, w, h = (int(round(v)) for v in r)
        w, h = max(8, min(w, self.w // 3)), max(8, min(h, self.h // 3))
        x = max(m, min(x, self.w - w - m))
        y = max(m, min(y, self.h - h - m))
        p = f[y:y + h, x:x + w]
        s = self.bg[y - m:y + h + m, x - m:x + w + m]
        _, _, at, _ = cv2.minMaxLoc(cv2.matchTemplate(s, p, cv2.TM_SQDIFF))
        q = s[at[1]:at[1] + h, at[0]:at[0] + w]
        d = cv2.GaussianBlur(cv2.absdiff(p, q), (5, 5), 0).max(2)
        return p, d > 28

    def person(self, f, r) -> Tuple[np.ndarray, np.ndarray]:
        """As stands_out, without their shadow: the same ground, evenly darker."""
        p, k = self.stands_out(f, r)
        x = max(self.m, min(int(round(r[0])), self.w - p.shape[1] - self.m))
        y = max(self.m, min(int(round(r[1])), self.h - p.shape[0] - self.m))
        a = cv2.GaussianBlur(p, (5, 5), 0).astype(np.float32) + 1.0
        b = cv2.GaussianBlur(self.bg[y:y + p.shape[0], x:x + p.shape[1]], (9, 9), 0).astype(np.float32) + 1.0
        q = a / b
        shade = (q.max(2) < 0.85) & (q.max(2) - q.min(2) < 0.13)
        return p, k & ~shade


def _colours(patch, mask) -> Optional[np.ndarray]:
    if int(mask.sum()) < 40:
        return None
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB)[mask].astype(np.int32)
    L = np.minimum(lab[:, 0] // 64, 3)
    a = np.clip((lab[:, 1] - 104) // 8, 0, 5)
    b = np.clip((lab[:, 2] - 104) // 8, 0, 5)
    hist = np.bincount(L * 36 + a * 6 + b, minlength=144).astype(np.float64)
    return hist / hist.sum()


def _alike(a, b) -> float:
    return 0.0 if a is None or b is None else float(np.sqrt(a * b).sum())


def follow(path: str, lo: float, hi: float, box, seed_t: float, progress=None,
           sizes: Optional[list] = None, area=None, walk=None, debug: Optional[list] = None
           ) -> Tuple[List[Tuple[float, float, float]], List[Tuple[float, float]]]:
    """Follow what is in `box` (normalised x, y, w, h) both ways from seed_t.

    Returns the samples as (time, x, y) and the gaps inside them as (from, to). Where the
    shooter was lost for good the samples simply end.
    """
    info = probe(path)
    step = max(0.5, (hi - lo) / 40.0)
    samples = [f.copy() for _, f in iter_frames(path, lo, hi, width=WORK_W, fps=1.0 / step,
                                                src_fps=info.fps)]
    seed = _frames(path, seed_t, min(info.duration, seed_t + 0.3), info.fps) or \
        _frames(path, max(0.0, seed_t - 0.3), seed_t, info.fps)[-1:]
    if len(samples) < 3 or not seed:
        applog.error("follow: no frames between %.2f and %.2f s of %s", lo, hi, path)
        return [], []
    sc = _Scene(samples)
    W, H = sc.w, sc.h
    f0 = seed[0][1]
    r0 = (int(box[0] * W), int(box[1] * H), max(8, int(box[2] * W)), max(8, int(box[3] * H)))
    p0, m0 = sc.stands_out(f0, r0)
    want = _colours(p0, m0)
    pp0, pm0 = sc.person(f0, r0)
    want_p = _colours(pp0, pm0)
    fill_p = max(0.02, float(pm0.mean()))
    # A shooter who stood in one place for most of the clip is part of the "empty" scene there,
    # and then the scene cannot be used to say that nobody is in the box.
    can_judge = float(m0.mean()) > 0.05 and want is not None
    # Filmed from higher up, or in flat light, even a shooter in plain sight stands out from
    # little of the box, so "nobody there" is measured against how much they stood out.
    empty = min(EMPTY, 0.4 * float(m0.mean()))
    limit = faultlines.limit_mask(area, walk)
    applog.step("follow", box=f"{r0[2]}x{r0[3]}", stands_out=round(float(m0.mean()), 2),
                can_judge=can_judge, limits=limit is not None)

    def allowed(cx, cy) -> bool:
        if limit is None:
            return True
        n = limit.shape[0]
        return bool(limit[int(np.clip(cy / H * n, 0, n - 1)), int(np.clip(cx / W * n, 0, n - 1))])

    def look_again(f, cx, cy, reach):
        """The person of the right colours within reach, if there is one."""
        d = cv2.GaussianBlur(cv2.absdiff(f, sc.bg), (0, 0), 3).max(2)
        m = cv2.morphologyEx((d > 26).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        n, _, st, cen = cv2.connectedComponentsWithStats(m, 8)
        best = (0.0, None)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < 0.12 * r0[2] * r0[3]:
                continue
            bx, by, bw, bh = st[i, :4]
            # a person's blob often has their shadow attached, so slide the box over all of it
            for gx in np.arange(bx, bx + max(1, bw - r0[2] // 2), max(4, r0[2] // 4)):
                for gy in np.arange(by, by + max(1, bh - r0[3] // 2), max(4, r0[3] // 4)):
                    qx, qy = gx + r0[2] / 2, gy + r0[3] / 2
                    if np.hypot(qx - cx, qy - cy) > reach or not allowed(qx, qy):
                        continue
                    r = (gx, gy, r0[2], r0[3])
                    p, k = sc.person(f, r)
                    if k.mean() < 0.35 * fill_p:
                        continue
                    s = _alike(want_p, _colours(p, k)) * (0.5 + 0.5 * min(1.0, k.mean() / fill_p))
                    if s > best[0]:
                        best = (s, r)
        s, r = best
        for _ in range(6 if r is not None else 0):
            # the first glimpse is often of their feet: settle onto the middle of the body
            _, k = sc.person(f, r)
            ys, xs = np.nonzero(k)
            if len(xs) < 40:
                break
            dx, dy = xs.mean() - k.shape[1] / 2, ys.mean() - k.shape[0] / 2
            r = (r[0] + dx, r[1] + dy, r[2], r[3])
            if abs(dx) + abs(dy) < 1.5:
                break
        return s, r

    total = max(0.1, hi - lo)
    seen = [0.0]

    def run(frames):
        tr = cv2.TrackerCSRT_create()
        tr.init(f0, r0)
        good, gaps, doubt = [], [], []
        last = (seed_t, r0[0] + r0[2] / 2, r0[1] + r0[3] / 2)
        lost_at = None
        for t, f in frames:
            seen[0] += 1.0 / FPS
            if progress and int(seen[0] * FPS) % 10 == 0:
                progress(min(0.99, seen[0] / total), "Following the shooter")
            if lost_at is not None:
                # looking for them: anywhere they could have run to since they were last seen
                gone = abs(t - last[0])
                if gone > 2.0:
                    break
                s, r = look_again(f, last[1], last[2], SPRINT * W * gone + r0[2])
                if s < 0.62:
                    continue
                tr = cv2.TrackerCSRT_create()
                tr.init(f, tuple(int(v) for v in r))
                gaps.append((last[0], t))
                lost_at, doubt = None, []
                last = (t, r[0] + r[2] / 2, r[1] + r[3] / 2)
                good.append(last)
                continue
            ok, r = tr.update(f)
            cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2
            fill = like = 1.0
            if ok and can_judge:
                p, k = sc.stands_out(f, r)
                fill, like = float(k.mean()), _alike(want, _colours(p, k))
            if debug is not None:
                debug.append((t, cx / W, cy / H, fill, like))
            if ok and fill >= empty and like >= UNLIKE and allowed(cx, cy):
                good.extend(doubt)
                doubt = []
                last = (t, cx, cy)
                good.append(last)
                if sizes is not None:
                    sizes.append(min(1.0, r[3] / H))
                continue
            if ok:
                doubt.append((t, cx, cy))
            if not ok or abs(t - last[0]) >= LOST_S:
                lost_at = last[0]               # lost from when the doubt began, not from now
        return good, gaps

    fwd, g1 = run(_forward(path, seed_t, hi, info.fps))
    bwd, g2 = run(_backward(path, seed_t, lo, info.fps))
    pts = sorted({round(t, 3): (t, x / W, y / H) for t, x, y in bwd + fwd}.values())
    gaps = sorted((min(a, b), max(a, b)) for a, b in g1 + g2)
    applog.step("follow done", points=len(pts), gaps=len(gaps),
                covers=f"{pts[0][0]:.2f}-{pts[-1][0]:.2f}" if pts else "nothing",
                asked=f"{lo:.2f}-{hi:.2f}")
    return pts, gaps
