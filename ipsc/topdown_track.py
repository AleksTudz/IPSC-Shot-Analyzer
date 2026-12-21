"""Shooter tracking for straight-down (drone / mast) video.

Person detectors are trained on people seen from the side; from straight above they find
nobody. A top-down bay has other strengths, which this tracker uses:

  1. the camera is (nearly) still  -> small drift is measured and cancelled,
  2. the bay is mostly empty        -> a background image (median over the clip) makes moving
                                       people stand out,
  3. long dark shadows              -> removed (darker, same colour as the ground),
  4. people dress differently       -> the shooter is followed by the colours of their clothing,
                                       weighed against everyone else's (e.g. the RO's red shirt),
  5. motion is continuous           -> a short gap (behind a wall) is bridged by prediction.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Tuple

import cv2
import numpy as np
from scipy import ndimage

from .media import iter_frames, probe

Box = Tuple[float, float, float, float]          # x, y, w, h as fractions of the frame
WORK_W = 960                                     # analysis width (people ~40 px tall at 1080p/2)


def _shift(ref: np.ndarray, cur: np.ndarray) -> Tuple[float, float]:
    (dx, dy), _ = cv2.phaseCorrelate(ref, cur)
    return dx, dy


def _drift(grays: List[np.ndarray]) -> List[Tuple[float, float]]:
    """Camera drift of every frame relative to the first. Many small fixed points are followed
    from frame to frame; a robust fit (RANSAC) ignores the few on moving people, so the people
    can't drag the estimate along. Steps are added up; with too few points a step counts as 0."""
    out = [(0.0, 0.0)]
    x = y = 0.0
    for a, b in zip(grays, grays[1:]):
        a8, b8 = a.astype(np.uint8), b.astype(np.uint8)
        p0 = cv2.goodFeaturesToTrack(a8, maxCorners=400, qualityLevel=0.01, minDistance=12)
        dx = dy = 0.0
        if p0 is not None and len(p0) >= 20:
            p1, st, _ = cv2.calcOpticalFlowPyrLK(a8, b8, p0, None, winSize=(21, 21), maxLevel=3)
            ok = st.ravel() == 1
            if ok.sum() >= 15:
                m, inl = cv2.estimateAffinePartial2D(p0[ok], p1[ok], method=cv2.RANSAC,
                                                     ransacReprojThreshold=1.5, maxIters=500)
                if m is not None and inl is not None and inl.sum() >= max(12, 0.4 * ok.sum()):
                    dx, dy = float(m[0, 2]), float(m[1, 2])
        x, y = x + dx, y + dy
        out.append((x, y))
    return out


def _warp(img: np.ndarray, dx: float, dy: float) -> np.ndarray:
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    return cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REPLICATE)


def _foreground(lab: np.ndarray, bg: np.ndarray) -> np.ndarray:
    """Pixels that differ from the empty bay, without shadows. Lab images (uint8)."""
    L, a, b = [lab[..., k].astype(np.int16) for k in range(3)]
    Lb, ab, bb = [bg[..., k].astype(np.int16) for k in range(3)]
    dchroma = np.abs(a - ab) + np.abs(b - bb)
    dl = L - Lb
    ratio = (L + 1) / (Lb + 1)
    shadow = (ratio > 0.25) & (ratio < 0.85) & (dchroma < 12)          # darker, same colour
    fg = ((np.abs(dl) > 28) | (dchroma > 18)) & ~shadow
    fg = fg.astype(np.uint8) * 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return fg


# Colours are taken in Lab, not hue/saturation. On a range almost everything is a muted grey, brown
# or olive, and hue is meaningless at low saturation - two different muted colours can share a hue
# while sitting far apart in Lab. Lightness is kept as a third axis so a dark shirt separates from
# pale gravel even when their colour is the same.
LAB_BINS = [6, 12, 12]
LAB_RANGE = [0, 256, 0, 256, 0, 256]


def _bins(lab: np.ndarray) -> np.ndarray:
    """Bin index per pixel, as one flat number – also the lookup for the back-projection below."""
    q = (lab.astype(np.uint16) * np.array(LAB_BINS, np.uint16)) >> 8
    return (q[..., 0] * LAB_BINS[1] + q[..., 1]) * LAB_BINS[2] + q[..., 2]


def _hist(lab: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Colour histogram of the masked pixels, in Lab.

    Done with numpy rather than cv2.calcHist / cv2.calcBackProject: three-dimensional
    back-projection returns nothing at all on some OpenCV builds, and a flat lookup table is both
    dependable and quicker here.
    """
    idx = _bins(lab)[mask > 0]
    h = np.bincount(idx.ravel(), minlength=int(np.prod(LAB_BINS))).astype(np.float32)
    h = h.reshape(LAB_BINS)
    # spread each bin into its neighbours in all three axes, so a shade the shooter wore for only a
    # moment still counts when the light shifts (a 3-D histogram is sparse by nature)
    h = ndimage.uniform_filter(h, size=3, mode="constant")   # odd window: symmetric, no half-bin shift
    return h / max(1.0, float(h.sum()))


def _spatial_prior(W: int, H: int, px: float, py: float, bw: int, bh: int) -> np.ndarray:
    """Falls away from where the shooter is expected to be, so someone dressed alike on the other
    side of the bay cannot steal the track."""
    sx, sy = max(12.0, bw * 1.9), max(12.0, bh * 1.9)
    xs = np.arange(W, dtype=np.float32) - px
    ys = np.arange(H, dtype=np.float32) - py
    gx = np.exp(-0.5 * (xs / sx) ** 2)
    gy = np.exp(-0.5 * (ys / sy) ** 2)
    return np.clip(np.outer(gy, gx), 0.12, 1.0)


def track_topdown(path: str, t_start: float, t_end: float, seed: Box, seed_t: Optional[float] = None,
                  progress: Optional[Callable[[float, str], None]] = None,
                  fps: float = 12.0, max_gap: float = 2.5,
                  sizes: Optional[List[float]] = None) -> List[Tuple[float, float, float]]:
    """Trace the shooter from t_start to t_end. `seed` is a box around the shooter at time seed_t
    (default t_start) – best at a moment where they stand apart from the RO; the trace then runs
    forwards AND backwards from there."""
    info = probe(path)
    use_fps = min(fps, info.fps)
    seed_t = t_start if seed_t is None else min(max(seed_t, t_start), t_end)
    # -- 1. frames (small), camera drift relative to the first frame ----------------------------
    frames, times = [], []
    for t, f in iter_frames(path, t_start, t_end, width=WORK_W, fps=use_fps, src_fps=info.fps):
        frames.append(f)
        times.append(t)
        if progress and len(frames) % 20 == 0:
            progress(0.35 * (t - t_start) / max(1e-6, t_end - t_start), "Reading video (top-down)")
    if not frames:
        return []
    H, W = frames[0].shape[:2]
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frames]
    shifts = _drift(grays)
    # -- 2. empty bay: median of aligned frames from the whole stretch ---------------------------
    pick = np.linspace(0, len(frames) - 1, min(45, len(frames))).astype(int)
    aligned = np.stack([_warp(frames[k], *shifts[k]) for k in pick])
    bg = cv2.cvtColor(np.median(aligned, axis=0).astype(np.uint8), cv2.COLOR_BGR2LAB)
    # -- 3. appearance model from the seed box (its middle only) ---------------------------------
    k0 = int(np.argmin([abs(t - seed_t) for t in times]))
    sx, sy, sw, sh = seed
    dx0, dy0 = shifts[k0]
    bw, bh = max(6, int(sw * W)), max(6, int(sh * H))
    bx, by = int(sx * W - dx0), int(sy * H - dy0)            # into aligned coordinates
    f0 = _warp(frames[k0], dx0, dy0)
    lab0 = cv2.cvtColor(f0, cv2.COLOR_BGR2LAB)
    fg0 = _foreground(lab0, bg)
    inside = np.zeros((H, W), np.uint8)
    inside[max(0, by):by + bh, max(0, bx):bx + bw] = 255
    core = np.zeros((H, W), np.uint8)                # colours from the middle of the box only, so
    cx0, cy0 = bx + bw // 2, by + bh // 2            # someone at its edge (the RO) isn't learned
    core[max(0, cy0 - int(bh * 0.3)):cy0 + int(bh * 0.3), max(0, cx0 - int(bw * 0.3)):cx0 + int(bw * 0.3)] = 255
    own_mask = cv2.bitwise_and(fg0, core)
    if cv2.countNonZero(own_mask) < 15:              # standing still: the box's middle as it is
        own_mask = core
    own0 = _hist(lab0, own_mask)
    others0 = _hist(lab0, cv2.bitwise_and(fg0, cv2.bitwise_not(inside))) + 1e-4
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 10, 0.5)
    total = len(frames)
    done = [0]

    def run(order):
        """Follow the shooter through frames in `order` (forwards or backwards in time)."""
        own = own0.copy()
        others = others0.copy()
        ratio = _ratio(own, others)
        cx, cy = bx + bw / 2, by + bh / 2
        vx = vy = 0.0
        last_seen = times[order[0]]
        out = []
        prev_t = None
        for k in order:
            t = times[k]
            dx, dy = shifts[k]
            fa = _warp(frames[k], dx, dy)
            lab = cv2.cvtColor(fa, cv2.COLOR_BGR2LAB)
            fg = _foreground(lab, bg)
            bp = _backproject(lab, ratio)
            dt = abs(t - prev_t) if prev_t is not None else 0.0
            prev_t = t
            px, py = cx + vx * dt, cy + vy * dt
            prior = _spatial_prior(W, H, px, py, bw, bh)
            win = (int(np.clip(px - bw / 2, 0, W - bw)), int(np.clip(py - bh / 2, 0, H - bh)), bw, bh)

            # Normally the colour match is masked to what is moving: that is what keeps the tracker
            # off a bay the shooter happens to match. But a hard mask is a single point of failure -
            # when it comes up empty (a shooter who has stood still long enough to become part of
            # the "empty bay", low contrast, deep shadow) the whole map goes to zero and the track
            # is lost. So if the masked map finds too little, the frame is tried again on colour
            # alone, against a stricter bar because that map carries more of the background with it.
            x0 = y0 = ww = hh = 0
            mass, sure = 0.0, False
            for masked in (True, False):
                if masked:
                    m = cv2.bitwise_and(bp, fg)
                    need = 0.04 * bw * bh
                else:
                    m = (bp.astype(np.float32) * (0.35 + 0.65 * (fg.astype(np.float32) / 255.0)))
                    m = m.astype(np.uint8)
                    need = 0.16 * bw * bh
                weight = (m.astype(np.float32) * prior).astype(np.uint8)
                _, (x0, y0, ww, hh) = cv2.meanShift(weight, win, crit)
                mass = float(weight[y0:y0 + hh, x0:x0 + ww].sum()) / 255.0
                if mass >= need:
                    sure = masked        # only a masked hit is trusted enough to learn from
                    break
                if not masked:
                    mass = 0.0           # neither pass found the shooter: coast
            if mass > 0:
                nx, ny = x0 + ww / 2, y0 + hh / 2
                if dt > 0:
                    a = 0.4
                    vx = a * (nx - cx) / dt + (1 - a) * vx
                    vy = a * (ny - cy) / dt + (1 - a) * vy
                cx, cy, last_seen = nx, ny, t
                m = np.zeros((H, W), np.uint8)
                m[y0:y0 + hh, x0:x0 + ww] = 255
                m = cv2.bitwise_and(m, fg)
                if sure and cv2.countNonZero(m) > 20:   # adapt slowly to turning / light
                    own = 0.9 * own + 0.1 * _hist(lab, m)
                    # whatever else is moving in the bay becomes a counter-example, so a second
                    # person in similar clothing is actively learned against rather than ignored
                    rest = cv2.bitwise_and(fg, cv2.bitwise_not(cv2.dilate(m, np.ones((9, 9), np.uint8))))
                    if cv2.countNonZero(rest) > 40:
                        others = 0.9 * others + 0.1 * (_hist(lab, rest) + 1e-4)
                    ratio = _ratio(own, others)
            else:                                       # hidden: coast, slowing down
                cx, cy = px, py
                vx *= 0.8
                vy *= 0.8
                if abs(t - last_seen) > max_gap:
                    break
            out.append((t, float(np.clip((cx + dx) / W, 0, 1)), float(np.clip((cy + dy) / H, 0, 1))))
            done[0] += 1
            if progress and done[0] % 10 == 0:
                progress(0.35 + 0.65 * done[0] / total, "Tracking shooter (top-down)")
        return out

    fwd = run(list(range(k0, total)))
    back = run(list(range(k0, -1, -1)))[1:]
    pts = sorted(back + fwd)
    if sizes is not None:
        sizes.append(max(bh / H, bw / H))
    return _smooth(pts)


def _ratio(own, others):
    """How much more this colour belongs to the shooter than to anything else moving, 0..255."""
    r = np.clip(own / (own + others), 0, 1)
    return (r / max(1e-6, float(r.max())) * 255).astype(np.float32).ravel()


def _backproject(lab: np.ndarray, ratio: np.ndarray) -> np.ndarray:
    """Paint each pixel with how much its colour looks like the shooter's."""
    return ratio[_bins(lab)].astype(np.uint8)


def _smooth(pts, k: int = 2):
    if len(pts) < 2 * k + 1:
        return pts
    a = np.array(pts)
    out = a.copy()
    for i in range(len(a)):
        lo, hi = max(0, i - k), min(len(a), i + k + 1)
        out[i, 1:] = a[lo:hi, 1:].mean(axis=0)
    return [tuple(map(float, r)) for r in out]


def run_start(trace: List[Tuple[float, float, float]], size: float) -> Optional[float]:
    """First moment the shooter leaves where they stood (moves > ~1 body size within 1 s)."""
    a = np.array(trace)
    if len(a) < 4:
        return None
    for i in range(len(a)):
        j = np.searchsorted(a[:, 0], a[i, 0] + 1.0)
        if j >= len(a):
            break
        if np.hypot(*(a[j, 1:] - a[i, 1:]) * np.array([16 / 9, 1.0])) > max(size, 0.04):
            return float(a[i, 0])
    return None


def movement_start(path: str, trace: List[Tuple[float, float, float]], size: float,
                   t_from: float = 0.0, t_to: Optional[float] = None, fps: float = 24.0) -> Optional[float]:
    """When the shooter starts moving at the start position (the draw / first movement). On silent
    top-down video the start signal comes ~0.2 s before this."""
    t_run = run_start(trace, size)
    if t_run is None:
        return None
    # where they stood just before running off
    a = np.array(trace)
    k = int(np.argmin(np.abs(a[:, 0] - (t_run - 0.3))))
    x0n, y0n = a[k, 1], a[k, 2]
    lo = max(t_from, t_run - 4.0)
    hi = t_run + 0.6 if t_to is None else min(t_to, t_run + 0.6)
    info = probe(path)
    prev, series = None, []
    for t, g in iter_frames(path, lo, hi, width=WORK_W, gray=True, fps=min(fps, info.fps), src_fps=info.fps):
        H, W = g.shape
        r = max(8, int(size * H * 0.6))
        cx, cy = int(x0n * W), int(y0n * H)
        roi = g[max(0, cy - r):cy + r, max(0, cx - r):cx + r].astype(np.float32)
        if prev is not None and prev.shape == roi.shape:
            series.append((t, float(np.abs(roi - prev).mean())))
        prev = roi
    if len(series) < 12:
        return t_run
    v = np.array([s for _, s in series])
    ts = np.array([t for t, _ in series])
    calm = v[(ts > t_run - 1.6) & (ts < t_run - 0.4)]   # the last moment of standing ready
    if calm.size < 6:
        calm = v[: max(6, len(v) // 3)]
    base = float(np.median(calm))
    noise = float(np.median(np.abs(calm - base))) + 0.05
    # video compression makes the still picture flicker in bursts: the start must beat those too
    # (single-frame flicker spikes are rejected by needing 3 frames in a row)
    thr = max(base + 2 * noise, 1.1 * float(np.percentile(calm, 95)))
    hot = v > thr
    for i in range(len(v) - 2):                    # sustained: 3 frames in a row
        if hot[i:i + 3].all():
            return series[i][0]
    return t_run
