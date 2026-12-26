"""Find the shooter in footage from a fixed viewpoint: the fastest-moving person in the clip.

Several people move on a stage - the RO follows the shooter up the bay, scorers walk in at the
end - but nobody else sprints. On five runs of the reference stage the shooter peaked at two to
four times the speed of the RO. So the whole clip is looked at first, everything that moves is
followed for as long as it can be told apart, and the fastest of them is the answer.

This only decides *who*, and gives one clear look at them. follow.py takes it from there.
"""
from __future__ import annotations

import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Tuple

import cv2
import numpy as np

from .i18n import tr as _tr
from . import applog, faultlines, people
from .media import iter_frames, probe

WORK_W = 960
FPS = 15.0
WINDOW = 1.0            # a sprint is kept up for this long; a flicker is not
MIN_SPEED = 30.0        # px/s at WORK_W. Slower than this and nobody in the clip is running


class _Steady:
    """Takes out the drone's movement, by the ground, so that only real movement is left."""

    EYE = np.float64([[1, 0, 0], [0, 1, 0]])

    def __init__(self, ref):
        self.ref = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
        self.p = cv2.goodFeaturesToTrack(self.ref, 400, 0.01, 12)
        self.orb = cv2.ORB_create(1500, fastThreshold=8)
        self.k, self.d = self.orb.detectAndCompute(self.ref, None)
        self.last = self.EYE

    def _flow(self, g, guess):
        """Follow the ground's corners from the reference, starting where the last frame had them."""
        if self.p is None or len(self.p) < 12:
            return None, 0.0
        start = (self.p[:, 0] @ guess[:, :2].T + guess[:, 2]).astype(np.float32)[:, None]
        q, ok, _ = cv2.calcOpticalFlowPyrLK(self.ref, g, self.p, start.copy(), winSize=(25, 25), maxLevel=3,
                                            flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
        k = ok.ravel() == 1
        if k.sum() < 12:
            return None, 0.0
        m, good = cv2.estimateAffinePartial2D(self.p[k], q[k], ransacReprojThreshold=2)
        return m, 0.0 if m is None else float(good.sum()) / len(self.p)

    def matrix(self, f) -> Optional[np.ndarray]:
        """Where the reference picture's ground is in this one, or None if it cannot be placed."""
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        m, sure = self._flow(g, self.last)
        if sure < 0.35:                              # the drone has jumped or turned: match the ground afresh
            k, d = self.orb.detectAndCompute(g, None)
            if d is not None and self.d is not None and len(d) > 30:
                pairs = [a for a, *b in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(self.d, d, k=2)
                         if b and a.distance < 0.75 * b[0].distance]
                if len(pairs) >= 15:
                    w, good = cv2.estimateAffinePartial2D(
                        np.float32([self.k[a.queryIdx].pt for a in pairs]),
                        np.float32([k[a.trainIdx].pt for a in pairs]), ransacReprojThreshold=3)
                    if w is not None and good.sum() >= 12:
                        m2, sure2 = self._flow(g, w)
                        m, sure = (m2, sure2) if sure2 > 0.15 else (w, 0.2)
        if m is None or sure < 0.12 or not 0.4 < np.hypot(m[0, 0], m[1, 0]) < 2.5:
            return None
        self.last = m
        return m

    def still(self, f, m):
        """The frame laid over the reference, and which of it the frame really shows."""
        h, w = f.shape[:2]
        back = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        shown = None
        if np.abs(m - self.EYE)[:, 2].max() > 2 or np.abs(m - self.EYE)[:, :2].max() > 0.004:
            shown = cv2.warpAffine(np.full((h, w), 255, np.uint8), m, (w, h), flags=back) == 255
            shown = cv2.erode(shown.astype(np.uint8), np.ones((13, 13), np.uint8), borderValue=1) > 0
        return cv2.warpAffine(f, m, (w, h), borderMode=cv2.BORDER_REPLICATE, flags=back), shown


def shadow_of(f, bg) -> np.ndarray:
    """The same ground, evenly darker. Darker than any shadow gets is dark clothing instead."""
    q = cv2.divide(cv2.add(f.astype(np.float32), (4.0, 4.0, 4.0, 0.0)),
                   cv2.add(bg.astype(np.float32), (4.0, 4.0, 4.0, 0.0)))
    b, g, r = cv2.split(q)
    hi, lo = cv2.max(cv2.max(b, g), r), cv2.min(cv2.min(b, g), r)
    return (hi < 0.85) & (hi > 0.42) & (hi - lo < 0.13)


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


STEP = 0.2


def _top_speed(p) -> Tuple[float, float]:
    """How fast they ran, and when: the speed they *kept up*, the same way, for WINDOW seconds.

    How far somebody got in a second is not enough. When two bystanders overlap, or a person and
    a shadow part, what is being followed jumps from the middle of both to the middle of one, and
    that is a huge speed for an instant. So each window is cut into short steps and the *middle*
    one counts, measured along the way they went: one jump among six steps is ignored, and
    swaying back and forth adds up to nothing.
    """
    best = (0.0, float(p[0, 0]))
    if p[-1, 0] - p[0, 0] < WINDOW:
        return best
    grid = np.arange(p[0, 0], p[-1, 0] + 1e-6, STEP / 2)
    x = np.stack([np.interp(grid, p[:, 0], p[:, d]) for d in (1, 2)], 1)
    n = int(round(WINDOW / (STEP / 2)))
    for i in range(0, len(grid) - n):
        way = x[i + n] - x[i]
        far = float(np.hypot(*way))
        if far < 1.0:
            continue
        steps = (x[i + 2:i + n + 1] - x[i:i + n - 1]) @ (way / far) / STEP
        v = float(min(np.percentile(steps, 40), far / WINDOW))
        if v > best[0]:
            best = (v, float(grid[i + n // 2]))
    return best


def fastest(path: str, lo: float, hi: float, progress=None, area=None, walk=None, ignore=None,
            crowd: Optional[dict] = None) -> Optional[dict]:
    """The fastest-moving person between lo and hi, or None if nobody ran.

    Returns {"t", "box" (normalised x, y, w, h), "speed", "at", "next", "others"}: a moment they
    are in plain view, the box round them then, their top speed and when, the runner-up's score,
    and the runners-up themselves, fastest first, in the same form.
    `ignore` is a list of normalised boxes that are not part of the scene. `crowd` is filled with
    everything that was seen to move, for people_at().
    """
    info = probe(path)
    n = 45
    some = [f.copy() for _, f in iter_frames(path, lo, hi, width=WORK_W, fps=max(0.2, n / max(1.0, hi - lo)),
                                             src_fps=info.fps)]
    if len(some) < 5:
        return None
    H, W = some[0].shape[:2]
    steady = _Steady(some[len(some) // 2])
    layers = []
    for f in some:
        m = steady.matrix(f)
        if m is None:
            continue
        g, shown = steady.still(f, m)
        if shown is not None:
            # Ground this frame does not show must not vote. Voting black and white by turns
            # cancels out, and leaves the middle value of the frames that do show it.
            g[~shown] = 255 * (len(layers) % 2)
        layers.append(g)
    if len(layers) < 5:
        applog.warn("fastest: only %d of %d frames could be laid over each other", len(layers), len(some))
        return None
    bg = np.median(np.stack(layers), axis=0).astype(np.uint8)
    unplaced = 0
    steady.last = steady.EYE
    del some, layers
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

    def look(f, m):
        g, shown = steady.still(f, m)
        return _movers(g, bg, soft, limit if shown is None else shown if limit is None else shown & limit)

    # Placing a frame needs the one before it. Finding what moves in it does not, and is most of
    # the work, so that is spread over the processor and collected again in order.
    workers = max(2, min(8, os.cpu_count() or 2))
    with ThreadPoolExecutor(workers) as pool:
        busy = deque()
        for t, f in iter_frames(path, lo, hi, width=WORK_W, fps=FPS, src_fps=info.fps):
            m = steady.matrix(f)
            if m is None:
                unplaced += 1
            else:
                mats[round(t, 3)] = m
                busy.append((t, pool.submit(look, f.copy(), m)))
            while len(busy) > 2 * workers:
                at, job = busy.popleft()
                links.add(at, job.result())
            if progress:
                progress(min(0.99, (t - lo) / max(0.1, hi - lo)), _tr("Looking for the fastest-moving person"))
        for at, job in busy:
            links.add(at, job.result())
    tracks = links.all()
    if crowd is not None:
        crowd.update(tracks=tracks, mats=mats, shape=(H, W))
    ranked = sorted(((*_top_speed(p), i) for i, p in enumerate(tracks)), reverse=True)[:12]
    ranked = [q for q in ranked if q[0] >= MIN_SPEED]
    found = []
    for speed, at, i in ranked:
        if sum(q["person"] >= 0.25 for q in found) >= 4 and speed < 0.5 * found[0]["speed"]:
            break                                   # enough people, and nobody left could win
        t, box, sure = _plain_view(path, tracks[i], at, mats, hidden, info, (H, W))
        # Whatever cannot be recognised as a person from any side is most likely a shadow or a
        # banner. It is kept, since the detector does miss people from above, but it has to be
        # twice as fast to win.
        found.append({"t": t, "box": box, "speed": speed, "at": at, "person": sure,
                      "score": speed * (1.0 if sure >= 0.25 else 0.5),
                      "from": float(tracks[i][0, 0]), "to": float(tracks[i][-1, 0])})
    found.sort(key=lambda q: -q["score"])
    applog.step("fastest", moving=len(tracks), unplaced=unplaced,
                top=" | ".join(f"{q['speed']:.0f}px/s@{q['at']:.1f}s person={q['person']:.2f} "
                               f"box={q['box'][0]:.2f},{q['box'][1]:.2f}" for q in found[:5]))
    if not found or (people.close_detector() is not None and max(q["person"] for q in found) < 0.25):
        return None                     # nobody ran, or nothing that ran can be told to be a person
    best = dict(found[0])
    best["next"] = found[1]["score"] if len(found) > 1 else 0.0
    best["others"] = found[1:6]
    return best


def _plain_view(path, p, at, mats, hidden, info, shape):
    """A moment this one is slow and seen whole, the box round them then, and whether the
    detector agrees that it is a person."""
    H, W = shape
    v = np.r_[0.0, np.hypot(np.diff(p[:, 1]), np.diff(p[:, 2])) / np.maximum(1e-3, np.diff(p[:, 0]))]
    v = np.convolve(np.pad(v, 3, "edge"), np.ones(7) / 7, "valid")[:len(p)]
    size = np.percentile(p[:, 5], 75)
    cost = v / 60 + np.abs(np.log(p[:, 5] / size)) + 0.1 * np.abs(p[:, 0] - at)
    for k, r in enumerate(p):
        y, x = int(r[2]), int(r[1])
        if hidden[max(0, y - 40):y + 40, max(0, x - 30):x + 30].any() or not (45 < y < H - 45):
            cost[k] += 5
    looks = []
    left = cost.copy()
    for _ in range(4):
        k = int(np.argmin(left))
        if not np.isfinite(left[k]):
            break
        looks.append(k)
        left[np.abs(p[:, 0] - p[k, 0]) < 0.5] = np.inf        # the next look is at another moment
    best = None
    for k in looks:
        r = p[k]
        m = mats[round(float(r[0]), 3)]
        c = m[:, :2] @ r[1:3] + m[:, 2]                       # back into the picture as it was filmed
        z = float(np.hypot(m[0, 0], m[1, 0]))
        w, h = float(np.clip(r[3] * z * 1.15, 30, 0.3 * W)), float(np.clip(r[4] * z * 1.15, 36, 0.5 * H))
        box, sure = _whole_person(path, float(r[0]),
                                  ((c[0] - w / 2) / W, (c[1] - h / 2) / H, w / W, h / H), info)
        if best is None or sure > best[2] + 0.1:
            best = (float(r[0]), box, sure)
        if sure >= 0.5:
            break
    return best


def _whole_person(path, t, box, info):
    """The detector's box where it knows the person: what moved is often only part of them."""
    eye = people.close_detector()
    f = next((f for _, f in iter_frames(path, t, min(info.duration, t + 0.3), width=1440,
                                        src_fps=info.fps)), None) if eye else None
    if f is None:
        return box, 0.0
    H, W = f.shape[:2]
    cx, cy = (box[0] + box[2] / 2) * W, (box[1] + box[3] / 2) * H
    half = int(min(max(120, 1.7 * max(box[2] * W, box[3] * H)), H // 2, W // 2))
    x0, y0 = int(np.clip(cx - half, 0, W - 2 * half)), int(np.clip(cy - half, 0, H - 2 * half))
    here = [(s, b) for b, s in eye.detect(f[y0:y0 + 2 * half, x0:x0 + 2 * half])
            if b[0] <= cx - x0 <= b[0] + b[2] and b[1] <= cy - y0 <= b[1] + b[3] and max(b[2], b[3]) < 1.4 * half]
    if not here:
        return box, 0.0
    sure, (x, y, w, h) = max(here)
    return ((x + x0 + 0.04 * w) / W, (y + y0 + 0.04 * h) / H, 0.92 * w / W, 0.92 * h / H), float(sure)


def top_speed_at(trace, seen_at: float, aspect=16 / 9, gap: float = 0.30) -> float:
    """When somebody who has been followed ran the fastest.

    Only the unbroken stretch round seen_at counts, where they are known for certain. Being found
    again somewhere else after a gap is not running there.
    """
    p = np.array([q[:3] for q in trace], float)
    cut = [0] + [k + 1 for k in range(len(p) - 1) if p[k + 1, 0] - p[k, 0] > gap] + [len(p)]
    p = min((p[a:b] for a, b in zip(cut, cut[1:])),
            key=lambda q: max(0.0, q[0, 0] - seen_at, seen_at - q[-1, 0])).copy()
    p[:, 1] *= WORK_W
    p[:, 2] *= WORK_W / aspect
    return _top_speed(p)[1]


def _present(crowd, t, slack=0.12):
    """The movers there at t: (their track, their place in it)."""
    out = []
    for p in crowd.get("tracks", []):
        if len(p) >= 8 and p[-1, 0] - p[0, 0] >= 0.7:
            k = int(np.argmin(np.abs(p[:, 0] - t)))
            if abs(p[k, 0] - t) <= slack:
                out.append((p, k))
    return out


def best_moment(crowd, near: float) -> float:
    """When the most movers are in the picture at once, during the run that has its sprint at `near`.

    Not later: when the run is over everybody walks out into the bay, and the shooter is hidden
    among them.
    """
    times = np.unique(np.round(np.concatenate([p[:, 0] for p in crowd["tracks"]] or [np.array([near])]), 1))
    run = times[(times >= near - 1.0) & (times <= near + 8.0)]
    times = run if len(run) else times
    return float(max(times, key=lambda t: (min(6, len(_present(crowd, t))), -abs(t - near))))


def people_at(path: str, t: float, crowd: dict) -> List[dict]:
    """Everybody to choose between at t: {"box": normalised x, y, w, h, "person": how sure}.

    The person detector goes over the ground where anything moved during the clip. Only if it sees
    nobody at all are the bare movers offered: next to people they are nearly always shadows.
    """
    info = probe(path)
    f = next((f for _, f in iter_frames(path, max(0.0, min(t, info.duration - 0.1)), info.duration, width=1920,
                                        src_fps=info.fps)), None)
    eye = people.close_detector()
    if f is None:
        return []
    H, W = f.shape[:2]
    h0, w0 = crowd.get("shape", (540, 960))
    mats = crowd.get("mats", {})
    movers, m = [], None
    if mats:
        m = mats[min(mats, key=lambda q: abs(q - t))]
    kx, ky = W / w0, H / h0

    def place(x, y):
        c = m[:, :2] @ np.array([x, y], float) + m[:, 2]
        return c[0] * kx, c[1] * ky
    for p, k in _present(crowd, t):
        cx, cy = place(p[k, 1], p[k, 2])
        w, h = max(30.0, p[k, 3] * 1.15) * kx, max(36.0, p[k, 4] * 1.15) * ky
        movers.append(((cx - w / 2, cy - h / 2, w, h), _top_speed(p)[0]))
    seen = []
    tracks = [p for p in crowd.get("tracks", []) if len(p) >= 8]
    if eye is not None:
        if tracks and m is not None:
            a = np.concatenate([p[:, 1:3] for p in tracks])
            c = np.array([place(*q) for q in (a.min(0), a.max(0), (a[:, 0].min(), a[:, 1].max()),
                                              (a[:, 0].max(), a[:, 1].min()))])
            (x0, y0), (x1, y1) = c.min(0) - 120, c.max(0) + 120
        else:
            x0, y0, x1, y1 = 0, 0, W, H
        size, step = 400, 290
        for ty in np.unique(np.clip(np.arange(y0, max(y0 + 1, y1), step), 0, max(0, H - size)).astype(int)):
            for tx in np.unique(np.clip(np.arange(x0, max(x0 + 1, x1), step), 0, max(0, W - size)).astype(int)):
                for (x, y, w, h), s in eye.detect(f[ty:ty + size, tx:tx + size]):
                    if s >= 0.3 and max(w, h) < 0.8 * size:
                        seen.append(((x + tx, y + ty, w, h), s))

    def same(a, b):
        ax, ay, bx, by = a[0] + a[2] / 2, a[1] + a[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
        return abs(ax - bx) < 0.5 * max(a[2], b[2]) and abs(ay - by) < 0.5 * max(a[3], b[3])
    out = []
    for b, s in sorted(seen, key=lambda q: -q[1]):
        if not any(same(b, q["box"]) for q in out):
            out.append({"box": b, "person": float(s)})
    for b, speed in sorted(movers, key=lambda q: -q[1]):
        if not seen and speed >= MIN_SPEED and not any(same(b, q["box"]) for q in out):
            out.append({"box": b, "person": 0.0})
    for q in out:
        x, y, w, h = q["box"]
        q["box"] = (float(x / W), float(y / H), float(w / W), float(h / H))
    return sorted(out, key=lambda q: q["box"][0])


def left_start(trace, size, at, aspect=16 / 9, fine=None) -> Optional[float]:
    """When the shooter left the start position: the end of the last stop before their sprint.

    `fine` is a closer estimate made from the picture. It is used if it agrees; seconds away
    from that, it has seen them shift their feet while waiting.
    """
    ends = [b for _, b, _, _ in major(trace, size, aspect)[1] if b <= at + 0.3]
    if not ends:
        return fine
    return fine if fine is not None and -1.0 <= fine - ends[-1] <= 0.5 else ends[-1]


def _ramp(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _smooth(xy, k=9):
    k = min(k, len(xy) - (1 - len(xy) % 2))
    if k < 3:
        return xy
    return np.stack([np.convolve(np.pad(xy[:, i], k // 2, "edge"), np.ones(k) / k, "valid") for i in (0, 1)], 1)


EASE_S = 0.6             # how far into a stop the arrival is spread, and out of it the leaving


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
        # A stop is one spot, but the shooter reaches it from its edge and leaves from its edge.
        # So the leg begins a little before they have quite left and ends a little after they have
        # arrived; jumping between the edge and the middle would look like a snap.
        def into(st):
            return min(EASE_S, 0.4 * (t[st[1]] - t[st[0]]))
        i = int(np.searchsorted(t, t[p[1]] - into(p))) if p else 0
        j = int(np.searchsorted(t, t[q[0]] + into(q))) if q else len(s)
        if j - i < 2:
            continue
        way = np.vstack(([p[2]] if p else []) + [s[i:j]] + ([q[2]] if q else [])).astype(np.float32)
        if p:
            way = way[[0] + [k for k in range(1, len(way)) if np.hypot(*(way[k] - p[2])) > r or k == len(way) - 1]]
        if q:
            way = way[[k for k in range(len(way) - 1) if np.hypot(*(way[k] - q[2])) > r or k == 0] + [len(way) - 1]]
        line = cv2.approxPolyDP(way.reshape(-1, 1, 2), 0.35 * r, False).reshape(-1, 2).astype(float)
        if len(line) < 2:
            continue
        # Keep the timing: each moment is put on the clean line beside where they really were. Only
        # near a stop is it shifted, little by little, so the leg starts and ends in its middle.
        far = np.r_[0.0, np.cumsum(np.hypot(*np.diff(line, axis=0).T))]
        at = np.linspace(0.0, far[-1], max(2, int(far[-1] * 1500)))
        spots = np.stack([np.interp(at, far, line[:, d]) for d in (0, 1)], 1)
        real, k = np.zeros(j - i), 0
        for n in range(j - i):
            ahead = spots[k:k + max(30, int(3000 * r))]          # forwards only, and not past a bend back
            k += int(np.argmin(np.hypot(*(ahead - s[i + n]).T)))
            real[n] = at[min(k, len(at) - 1)]
        when = t[i:j]
        if p:
            real -= real[0] * (1 - _ramp((when - when[0]) / (2 * into(p) + 1e-9)))
        if q:
            real += (far[-1] - real[-1]) * _ramp((when - when[-1]) / (2 * into(q) + 1e-9) + 1)
        # A correction by the tracker is not a leap. It is the speed that is evened out: across a
        # gap one step is long because it took long.
        dt = np.maximum(1e-3, np.diff(when))
        pace = np.diff(np.maximum.accumulate(real)) / dt
        if len(pace) >= 15:
            pace = np.convolve(np.pad(pace, 3, "edge"), np.ones(7) / 7, "valid")
        gone = np.r_[0.0, np.cumsum(pace * dt)]
        gone = real[0] + gone * (real[-1] - real[0]) / max(1e-9, gone[-1])
        out[i:j] = np.stack([np.interp(gone, far, line[:, d]) for d in (0, 1)], 1)
    out[:, 0] /= aspect
    return ([(float(tt), float(x), float(y)) for tt, (x, y) in zip(t, out)],
            [(float(t[i]), float(t[j]), float(c[0] / aspect), float(c[1])) for i, j, c in stays])
