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

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional, Tuple

import cv2
import numpy as np

from . import applog, faultlines, people
from .media import iter_frames, probe

WORK_W = 1440
FPS = 24.0
CHUNK = 3.0             # seconds decoded at a time: a whole clip at this size is gigabytes
EMPTY = 0.10            # less of the box than this differs from the empty scene: nobody there
UNLIKE = 0.40           # colour similarity to the shooter below this is somebody else
SAME = 0.55             # a person this like the shooter in colour can be the shooter
LOST_S = 0.5            # this long without them is lost, not a glitch
BY = "follow"            # Track.trace_by for traces made here, whose gaps are real
BRIDGE = 1.0            # a gap shorter than this is drawn as a dashed line: nobody gets far in it
GAP = 0.30              # samples further apart than this are a gap, not a step
PROOF_S = 1.4           # someone found again must be recognised as a person within this long
CHECK_S = 0.4           # how often the person detector is asked whether it is still them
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


def same_person(old, new, size: float, aspect: float = 16 / 9) -> bool:
    """Whether two traces are of one person: side by side for most of the time they share."""
    if len(old) < 2 or len(new) < 2:
        return False
    t, u = np.array([q[0] for q in old]), np.array([q[0] for q in new])
    k = np.clip(np.searchsorted(t, u), 1, len(t) - 1)
    k -= (u - t[k - 1]) < (t[k] - u)
    near = np.abs(t[k] - u) < 0.1
    if near.sum() < 12:
        return bool(near.sum() == 0)            # nothing shared: this fills in where there was nothing
    a, b = np.array(old)[k[near]], np.array(new)[near]
    off = np.hypot((a[:, 1] - b[:, 1]) * aspect, a[:, 2] - b[:, 2])
    return bool(np.median(off) < 0.6 * max(0.04, size))


def breaks(trace) -> List[Tuple[float, float]]:
    """Where the line has to stop and start again: from, to."""
    return [(p[0], q[0]) for p, q in zip(trace, trace[1:]) if q[0] - p[0] > GAP]


def _frames(path, a, b, src_fps):
    return [(t, f.copy()) for t, f in iter_frames(path, a, b, width=WORK_W, fps=FPS, src_fps=src_fps)]


def _forward(path, t0, hi, src_fps):
    for t, f in iter_frames(path, t0, hi, width=WORK_W, fps=FPS, src_fps=src_fps):
        yield t, f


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
        shade = (q.max(2) < 0.85) & (q.max(2) > 0.42) & (q.max(2) - q.min(2) < 0.13)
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


def _tracker(f, r):
    """A tracker on that box, moved just inside the picture if it hangs over the edge, where
    OpenCV would stop with an error."""
    H, W = f.shape[:2]
    w, h = min(int(r[2]), W), min(int(r[3]), H)
    tr = cv2.TrackerCSRT_create()
    tr.init(f, (max(0, min(int(r[0]), W - w)), max(0, min(int(r[1]), H - h)), w, h))
    return tr


def follow(path: str, lo: float, hi: float, box, seed_t: float, progress=None,
           sizes: Optional[list] = None, area=None, walk=None, debug: Optional[list] = None, eye="auto"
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

    if eye == "auto":
        eye = people.close_detector()

    def spot(f, cx, cy, half):
        """People near a point: (score, colour likeness, box)."""
        half = int(min(half, H // 2, W // 2))
        x0, y0 = int(np.clip(cx - half, 0, W - 2 * half)), int(np.clip(cy - half, 0, H - 2 * half))
        out = []
        for (x, y, w, h), s in own.eye.detect(f[y0:y0 + 2 * half, x0:x0 + 2 * half]):
            if not (0.3 * r0[2] < w < 3 * r0[2] and 0.3 * r0[3] < h < 3 * r0[3]):
                continue
            b = (x + x0, y + y0, w, h)
            p, k = sc.stands_out(f, (b[0] + 0.15 * w, b[1] + 0.15 * h, 0.7 * w, 0.7 * h))
            c = _colours(p, k)
            like = max((_alike(m, c) for m in own.looks), default=1.0)
            rival = max((_alike(m, c) for m in own.others), default=0.0)
            # likeness to the shooter, or nothing if they are more like somebody else on the stage
            out.append((s, like if like >= rival else min(like, SAME - 0.01), b, c, rival > like))
        return out

    def learn(seen_now, cx, cy):
        """Remember what the shooter looks like, and what the people beside them look like."""
        them = [d for d in seen_now if d[2][0] < cx < d[2][0] + d[2][2] and d[2][1] < cy < d[2][1] + d[2][3]]
        away = [d for d in seen_now if np.hypot(middle(d[2])[0] - cx, middle(d[2])[1] - cy) > 0.8 * d[2][3]]
        for d in away:
            if d[0] >= 0.4 and d[1] < 0.75 and d[3] is not None and len(own.others) < 12:
                own.others.append(d[3])
        if len(them) == 1 and not away and them[0][0] >= 0.5 and them[0][1] >= 0.7 \
                and them[0][3] is not None and len(own.looks) < 8:
            own.looks.append(them[0][3])

    def middle(b):
        return b[0] + b[2] / 2, b[1] + b[3] / 2

    close = 1.7 * max(r0[2], r0[3])
    # What each pass has learned is its own: forwards and backwards run at the same time, on their
    # own threads, and a detector can only look at one picture at once.
    own = threading.local()
    own.eye, own.looks, own.others = eye, [], []        # the shooter, and everybody else
    if eye is not None:
        # what the detector's own box of the shooter looks like, to tell them from the RO by
        c0 = (r0[0] + r0[2] / 2, r0[1] + r0[3] / 2)
        near = [d for d in spot(f0, *c0, close)
                if abs(middle(d[2])[0] - c0[0]) < 0.6 * r0[2] and abs(middle(d[2])[1] - c0[1]) < 0.6 * r0[3]]
        if near:
            x, y, w, h = max(near, key=lambda d: d[0])[2]
            p, k = sc.stands_out(f0, (x + 0.15 * w, y + 0.15 * h, 0.7 * w, 0.7 * h))
            own.looks.append(_colours(p, k))
        own.looks[:] = [c for c in own.looks if c is not None] or [c for c in (want_p, want) if c is not None][:1]

    total = max(0.1, hi - lo)
    seen = [0.0]

    first_looks = list(own.looks)

    def run(frames, sizes, second=False):
        own.eye = people.another_detector() if second and eye is not None else eye
        own.looks, own.others = list(first_looks), []
        tr = _tracker(f0, r0)
        good, gaps, doubt = [], [], []
        last = (seed_t, r0[0] + r0[2] / 2, r0[1] + r0[3] / 2)
        lost_at = None
        checked, strikes = seed_t, 0
        unproven = None                         # (since when, last sure sample) after a blind re-find
        for t, f in frames:
            seen[0] += 1.0 / FPS
            if progress and int(seen[0] * FPS) % 10 == 0:
                progress(min(0.99, seen[0] / total), "Following the shooter")
            if lost_at is not None:
                # looking for them: anywhere they could have run to since they were last seen
                gone = abs(t - last[0])
                if gone > (4.0 if eye is not None else 2.0):
                    break
                reach = SPRINT * W * gone + r0[2]
                s, r = 0.0, None
                sure = False
                if eye is not None and abs(t - checked) >= 0.12:
                    checked = t
                    here = [d for d in spot(f, last[1], last[2], max(close, min(reach, 2.2 * close)))
                            if d[0] >= 0.3 and d[1] >= SAME and allowed(*middle(d[2]))
                            and np.hypot(middle(d[2])[0] - last[1], middle(d[2])[1] - last[2]) < reach]
                    if here:
                        b = max(here, key=lambda d: d[0] * d[1])[2]
                        cx, cy = middle(b)
                        sure = True
                        s, r = 1.0, (cx - r0[2] / 2, cy - r0[3] / 2, r0[2], r0[3])
                if r is None:
                    s, r = look_again(f, last[1], last[2], reach)
                if s < 0.62:
                    continue
                if eye is not None and not sure:
                    qx, qy = r[0] + r[2] / 2, r[1] + r[3] / 2
                    if any(d[4] and d[2][0] < qx < d[2][0] + d[2][2] and d[2][1] < qy < d[2][1] + d[2][3]
                           for d in spot(f, qx, qy, close)):
                        continue                # that is the RO, or somebody else already met
                strikes = 0
                unproven = None if sure or eye is None else (t, last, len(good))
                tr = _tracker(f, r)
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
            if ok and eye is not None and abs(t - checked) >= CHECK_S:
                # Dark clothes and a shadow are the same colours, and a shadow has no head. When
                # there is a person of the right colours just beside the box and nobody in it,
                # twice running, the box is on the shadow and they are over there.
                checked = t
                seen_now = spot(f, cx, cy, close)
                learn(seen_now, cx, cy)
                inside = [d for d in seen_now if d[2][0] < cx < d[2][0] + d[2][2]
                          and d[2][1] < cy < d[2][1] + d[2][3]]
                other = [d for d in seen_now if d not in inside and d[0] >= 0.35 and d[1] >= SAME
                         and allowed(*middle(d[2]))]
                them = [d for d in inside if d[1] >= SAME]
                if them:
                    strikes, unproven = 0, None
                    s, _, b = max(them, key=lambda d: d[0])[:3]
                    mx, my = middle(b)
                    if s >= 0.5 and np.hypot(mx - cx, my - cy) > 0.28 * max(r0[2], r0[3]):
                        # still them, but the box has slid to their edge: centre it again
                        cx, cy = mx, my
                        r = (cx - r0[2] / 2, cy - r0[3] / 2, r0[2], r0[3])
                        tr = _tracker(f, r)
                elif not other and any(d[4] and d[0] >= 0.35 for d in inside):
                    # the only person here is known to be somebody else
                    strikes += 1
                    if strikes == 1:
                        slipped = last[0]
                    else:
                        good[:] = [g for g in good if abs(g[0] - seed_t) < abs(slipped - seed_t)]
                        if good:
                            last = good[-1]
                        lost_at, doubt, strikes = last[0], [], 0
                        continue
                elif not other:
                    strikes = 0
                    if unproven is not None and abs(t - unproven[0]) >= PROOF_S:
                        # nobody has been seen where they were supposedly found again
                        _, last, keep = unproven
                        del good[keep:]
                        gaps.pop()
                        lost_at, doubt, unproven = last[0], [], None
                        continue
                else:
                    strikes += 1
                    if strikes == 1:
                        slipped = last[0]
                    elif strikes >= 2:
                        b = max(other, key=lambda d: d[0] * d[1])[2]
                        cx, cy = middle(b)
                        r = (cx - r0[2] / 2, cy - r0[3] / 2, r0[2], r0[3])
                        tr = _tracker(f, r)
                        good[:] = [g for g in good if abs(g[0] - seed_t) < abs(slipped - seed_t)]
                        doubt, strikes, unproven = [], 0, None
                        gaps.append((good[-1][0] if good else seed_t, t))
                        last = (t, cx, cy)
                        good.append(last)
                        continue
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
        if unproven is not None:                # found again at the very end, and never confirmed
            del good[unproven[2]:]
            gaps.pop()
        return good, gaps

    back: list = []
    with ThreadPoolExecutor(1) as pool:
        other = pool.submit(run, _backward(path, seed_t, lo, info.fps), back if sizes is not None else None, True)
        fwd, g1 = run(_forward(path, seed_t, hi, info.fps), sizes)
        bwd, g2 = other.result()
    if sizes is not None:
        sizes.extend(back)
    pts = sorted({round(t, 3): (t, x / W, y / H) for t, x, y in bwd + fwd}.values())
    gaps = sorted((min(a, b), max(a, b)) for a, b in g1 + g2)
    applog.step("follow done", points=len(pts), gaps=len(gaps),
                covers=f"{pts[0][0]:.2f}-{pts[-1][0]:.2f}" if pts else "nothing",
                asked=f"{lo:.2f}-{hi:.2f}")
    return pts, gaps
