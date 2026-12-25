"""Find the shooter in footage from a fixed viewpoint: the fastest-moving person in the clip.

Several people move on a stage - the RO follows the shooter up the bay, scorers walk in at the
end - but nobody else sprints. On five runs of the reference stage the shooter peaked at two to
four times the speed of the RO. So the whole clip is looked at first, everything that moves is
followed for as long as it can be told apart, and the fastest of them is the answer.

This only decides *who*, and gives one clear look at them. follow.py takes it from there.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import cv2
import numpy as np

from . import applog, faultlines, people
from .media import iter_frames, probe

WORK_W = 960
FPS = 15.0
WINDOW = 0.8            # speed is how far they got in this long, so a flicker is not a sprint
MIN_SPEED = 45.0        # px/s at WORK_W. Slower than this and nobody in the clip is running


class _Steady:
    """Takes out the drone's drift, by the ground, so that only real movement is left."""

    def __init__(self, ref):
        self.ref = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
        self.p = cv2.goodFeaturesToTrack(self.ref, 400, 0.01, 12)

    def matrix(self, f) -> np.ndarray:
        eye = np.float64([[1, 0, 0], [0, 1, 0]])
        if self.p is None or len(self.p) < 12:
            return eye
        q, ok, _ = cv2.calcOpticalFlowPyrLK(self.ref, cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), self.p, None,
                                            winSize=(31, 31), maxLevel=4)
        k = ok.ravel() == 1
        if k.sum() < 12:
            return eye
        m, _ = cv2.estimateAffinePartial2D(self.p[k], q[k], ransacReprojThreshold=2)
        if m is None or abs(np.hypot(m[0, 0], m[1, 0]) - 1) > 0.05:
            return eye                                       # that is a bad fit, not a drone
        return m

    def still(self, f, m):
        return cv2.warpAffine(f, m, (f.shape[1], f.shape[0]), borderMode=cv2.BORDER_REPLICATE,
                              flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


def shadow_of(f, bg) -> np.ndarray:
    """The same ground, evenly darker. Darker than any shadow gets is dark clothing instead."""
    q = (f.astype(np.float32) + 4) / (bg.astype(np.float32) + 4)
    hi = q.max(2)
    return (hi < 0.85) & (hi > 0.42) & (hi - q.min(2) < 0.13)


def _movers(f, bg, soft_bg, limit):
    d = cv2.GaussianBlur(cv2.absdiff(f, bg), (0, 0), 1.5).max(2)
    m = ((d > 22) & ~shadow_of(f, soft_bg)).astype(np.uint8)
    if limit is not None:
        m[~limit] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, _, st, c = cv2.connectedComponentsWithStats(m, 8)
    big = 0.45 * f.shape[0]
    return [(c[i][0], c[i][1], st[i][2], st[i][3], st[i][4]) for i in range(1, n)
            if st[i][4] >= 90 and max(st[i][2], st[i][3]) < big]


class _Links:
    """Joins what moved in one frame to what moved in the next."""

    def __init__(self):
        self.live, self.done = [], []

    def add(self, t, found):
        pairs = []
        for i, (pts, v) in enumerate(self.live):
            dt = t - pts[-1][0]
            for j, b in enumerate(found):
                off = np.hypot(b[0] - pts[-1][1] - v[0] * dt, b[1] - pts[-1][2] - v[1] * dt)
                same = min(b[4], pts[-1][5]) / max(b[4], pts[-1][5])
                if off < 14 + 60 * dt and same > 0.3:
                    pairs.append((off + 10 * (1 - same), i, j))
        ui, uj = set(), set()
        for _, i, j in sorted(pairs):
            if i in ui or j in uj:
                continue
            ui.add(i)
            uj.add(j)
            pts, v = self.live[i]
            dt = max(1e-3, t - pts[-1][0])
            b = found[j]
            v[0] = 0.6 * v[0] + 0.4 * (b[0] - pts[-1][1]) / dt
            v[1] = 0.6 * v[1] + 0.4 * (b[1] - pts[-1][2]) / dt
            pts.append((t, *b))
        self.live += [([(t, *b)], [0.0, 0.0]) for j, b in enumerate(found) if j not in uj]
        self.done += [p for p, _ in self.live if t - p[-1][0] >= 0.35]
        self.live = [(p, v) for p, v in self.live if t - p[-1][0] < 0.35]

    def all(self) -> List[np.ndarray]:
        return [np.array(p) for p in self.done + [p for p, _ in self.live] if len(p) >= 5]


def _top_speed(p) -> Tuple[float, float]:
    best = (0.0, float(p[0, 0]))
    for i in range(len(p)):
        j = int(np.searchsorted(p[:, 0], p[i, 0] + WINDOW - 0.03))
        if j < len(p):
            s = float(np.hypot(*(p[j, 1:3] - p[i, 1:3])) / (p[j, 0] - p[i, 0]))
            if s > best[0]:
                best = (s, float((p[i, 0] + p[j, 0]) / 2))
    return best


def fastest(path: str, lo: float, hi: float, progress=None, area=None, walk=None, ignore=None
            ) -> Optional[dict]:
    """The fastest-moving person between lo and hi, or None if nobody ran.

    Returns {"t", "box" (normalised x, y, w, h), "speed", "at", "next"}: a moment they are in
    plain view, the box round them then, their top speed and when, and the runner-up's speed.
    `ignore` is a list of normalised boxes that are not part of the scene.
    """
    info = probe(path)
    n = 45
    some = [f.copy() for _, f in iter_frames(path, lo, hi, width=WORK_W, fps=max(0.2, n / max(1.0, hi - lo)),
                                             src_fps=info.fps)]
    if len(some) < 5:
        return None
    H, W = some[0].shape[:2]
    steady = _Steady(some[len(some) // 2])
    bg = np.median(np.stack([steady.still(f, steady.matrix(f)) for f in some]), axis=0).astype(np.uint8)
    del some
    soft = cv2.GaussianBlur(bg, (0, 0), 2)
    limit = faultlines.limit_mask(area, walk)
    if limit is not None:
        limit = cv2.resize(limit, (W, H), interpolation=cv2.INTER_NEAREST) > 0
    hidden = np.zeros((H, W), bool)
    for x, y, w, h in ignore or []:
        hidden[int(y * H):int((y + h) * H) + 1, int(x * W):int((x + w) * W) + 1] = True
    if hidden.any():
        limit = ~hidden if limit is None else limit & ~hidden
    links, mats = _Links(), {}
    for t, f in iter_frames(path, lo, hi, width=WORK_W, fps=FPS, src_fps=info.fps):
        m = steady.matrix(f)
        mats[round(t, 3)] = m
        links.add(t, _movers(steady.still(f, m), bg, soft, limit))
        if progress:
            progress(min(0.99, (t - lo) / max(0.1, hi - lo)), "Looking for the fastest-moving person")
    ranked = sorted(((*_top_speed(p), i) for i, p in enumerate(links.all())), reverse=True)
    tracks = links.all()
    applog.step("fastest", moving=len(tracks),
                top=" ".join(f"{s:.0f}px/s@{at:.1f}s" for s, at, _ in ranked[:4]))
    if not ranked or ranked[0][0] < MIN_SPEED:
        return None
    speed, at, i = ranked[0]
    p = tracks[i]
    # The box is taken where that same person is slow and seen whole, near the sprint: a picture
    # of a blur is a poor thing to follow.
    v = np.r_[0.0, np.hypot(np.diff(p[:, 1]), np.diff(p[:, 2])) / np.maximum(1e-3, np.diff(p[:, 0]))]
    v = np.convolve(np.pad(v, 3, "edge"), np.ones(7) / 7, "valid")
    size = np.percentile(p[:, 5], 75)
    cost = v / 60 + np.abs(np.log(p[:, 5] / size)) + 0.1 * np.abs(p[:, 0] - at)
    for k, r in enumerate(p):
        y, x = int(r[2]), int(r[1])
        if hidden[max(0, y - 40):y + 40, max(0, x - 30):x + 30].any() or not (45 < y < H - 45):
            cost[k] += 5
    r = p[int(np.argmin(cost))]
    m = mats[round(float(r[0]), 3)]
    c = m[:, :2] @ r[1:3] + m[:, 2]                      # back into the picture as it was filmed
    w, h = float(np.clip(r[3] * 1.15, 30, 0.3 * W)), float(np.clip(r[4] * 1.15, 36, 0.5 * H))
    box = _whole_person(path, float(r[0]), ((c[0] - w / 2) / W, (c[1] - h / 2) / H, w / W, h / H), info)
    return {"t": float(r[0]), "box": box,
            "speed": speed, "at": at, "next": ranked[1][0] if len(ranked) > 1 else 0.0}


def _whole_person(path, t, box, info):
    """The detector's box where it knows the person: what moved is often only part of them."""
    eye = people.close_detector()
    f = next((f for _, f in iter_frames(path, t, min(info.duration, t + 0.3), width=1440,
                                        src_fps=info.fps)), None) if eye else None
    if f is None:
        return box
    H, W = f.shape[:2]
    cx, cy = (box[0] + box[2] / 2) * W, (box[1] + box[3] / 2) * H
    half = int(min(max(120, 1.7 * max(box[2] * W, box[3] * H)), H // 2, W // 2))
    x0, y0 = int(np.clip(cx - half, 0, W - 2 * half)), int(np.clip(cy - half, 0, H - 2 * half))
    here = [(s, b) for b, s in eye.detect(f[y0:y0 + 2 * half, x0:x0 + 2 * half])
            if b[0] <= cx - x0 <= b[0] + b[2] and b[1] <= cy - y0 <= b[1] + b[3] and max(b[2], b[3]) < 1.4 * half]
    if not here:
        return box
    x, y, w, h = max(here)[1]
    return (x + x0 + 0.04 * w) / W, (y + y0 + 0.04 * h) / H, 0.92 * w / W, 0.92 * h / H


def _smooth(xy, k=9):
    k = min(k, len(xy) - (1 - len(xy) % 2))
    if k < 3:
        return xy
    return np.stack([np.convolve(np.pad(xy[:, i], k // 2, "edge"), np.ones(k) / k, "valid") for i in (0, 1)], 1)


def major(trace, size: float, aspect: float = 16 / 9, gap: float = 0.30, dwell: float = 0.7
          ) -> Tuple[List[tuple], List[tuple]]:
    """The run as stops with clean legs between them, on the original timing.

    `size` is the shooter's box height in frame heights: moving less than a third of that is
    shifting weight, not going anywhere. Returns the trace and the stops as (from, to, x, y).
    """
    if len(trace) < 3:
        return list(trace), []
    a = np.array([q[:3] for q in trace], float)
    a[:, 1] *= aspect                                        # so a pixel is as wide as it is tall
    cut = [0] + [i + 1 for i in range(len(a) - 1) if a[i + 1, 0] - a[i, 0] > gap] + [len(a)]
    s = np.vstack([_smooth(a[i:j, 1:3]) for i, j in zip(cut, cut[1:])])
    t, r = a[:, 0], 0.32 * max(0.03, min(size or 0.1, 0.4))
    stays: List[list] = []
    for lo, hi in zip(cut, cut[1:]):
        i = lo
        while i < hi:
            j = i
            while j + 1 < hi and np.hypot(*(s[i:j + 2] - np.median(s[i:j + 2], 0)).T).max() <= r:
                j += 1
            if t[j] - t[i] >= dwell:
                c = np.median(s[i:j + 1], 0)
                if stays and np.hypot(*(stays[-1][2] - c)) < 1.5 * r and t[i] - t[stays[-1][1]] < 1.0:
                    p = stays[-1]                            # shuffled on the spot: the same stop
                    w0, w1 = t[p[1]] - t[p[0]], t[j] - t[i]
                    p[1], p[2] = j, (p[2] * w0 + c * w1) / (w0 + w1)
                else:
                    stays.append([i, j, c])
                i = j + 1
            else:
                i += 1
    out = s.copy()
    for i, j, c in stays:
        out[i:j + 1] = c
    legs = [(-1, None)] + [(k, st) for k, st in enumerate(stays)] + [(len(stays), None)]
    for (_, p), (_, q) in zip(legs, legs[1:]):
        i, j = (p[1] + 1 if p else 0), (q[0] if q else len(s))
        if i >= j:
            continue
        way = np.vstack(([p[2]] if p else []) + [s[i:j]] + ([q[2]] if q else [])).astype(np.float32)
        line = cv2.approxPolyDP(way.reshape(-1, 1, 2), 0.35 * r, False).reshape(-1, 2).astype(float)
        if len(line) < 2:
            continue
        # keep the timing: each moment goes as far along the clean line as it had come in fact
        real = np.r_[0.0, np.cumsum(np.hypot(*np.diff(way, axis=0).T))]
        real = real / max(1e-9, real[-1])
        far = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
        far = far / max(1e-9, far[-1])
        k = np.arange(i, j) - i + (1 if p else 0)
        out[i:j] = np.stack([np.interp(real[k], far, line[:, d]) for d in (0, 1)], 1)
    out[:, 0] /= aspect
    return ([(float(tt), float(x), float(y)) for tt, (x, y) in zip(t, out)],
            [(float(t[i]), float(t[j]), float(c[0] / aspect), float(c[1])) for i, j, c in stays])
