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

from .i18n import tr as _tr
from . import applog
from .media import iter_frames, probe

Box = Tuple[float, float, float, float]          # x, y, w, h as fractions of the frame
WORK_W = 960
# How well the shooter's own patch must still match for them to count as still being there,
# and how well a moving thing must match for the track to move to it. The first is the one
# that keeps a stationary shooter; the second is the one that keeps the RO out.
HOLD_FRAC = 0.72      # of how well the shooter matches themselves a moment later
MOVE_FRAC = 0.62
# How much better than its surroundings a match must be to count as the shooter at all.
STAND_MIN = 1.30                                     # analysis width (people ~40 px tall at 1080p/2)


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
    # A long shadow is much darker than the ground it falls on, so the lower end of this
    # range has to stay low. Raising it was enough to stop shadows counting as shadow, and
    # the lump then became body-plus-shadow whose centre is a stride from the person.
    shadow = (ratio > 0.25) & (ratio < 0.88) & (dchroma < 12)          # darker, same colour
    # Looser than it was. A shooter in dark clothing crossing dark gravel differs from the
    # empty bay by far less than the old 28/18 asked for, so most of them never became a
    # lump at all and the tracker had nothing to hold on to. Shape gating downstream is what
    # keeps the extra noise this lets through from being mistaken for a person.
    fg = ((np.abs(dl) > 14) | (dchroma > 10)) & ~shadow
    fg = fg.astype(np.uint8) * 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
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


def _mmatch(frame: np.ndarray, tmpl, tmsk, x0: int, y0: int, x1: int, y1: int,
            bias: float = 0.0) -> Tuple[Optional[Tuple[float, float]], float, float]:
    """Find the shooter in a region, counting only the pixels that are the shooter.

    An unmasked patch of a top-down shooter is mostly the ground they are standing on, so it
    matches bare ground about as well as it matches them - which is how a track ends up
    parked on gravel, holding happily, while the shooter runs off. Weighting the comparison
    by the body pixels alone removes the ground from both sides of it.
    """
    if tmpl is None or tmsk is None:
        return None, 0.0, 0.0
    th, tw = tmpl.shape[:2]
    x0 = int(np.clip(x0, 0, max(0, frame.shape[1] - tw - 1)))
    y0 = int(np.clip(y0, 0, max(0, frame.shape[0] - th - 1)))
    x1 = int(np.clip(x1, x0 + 1, frame.shape[1] - tw))
    y1 = int(np.clip(y1, y0 + 1, frame.shape[0] - th))
    area = frame[y0:y1 + th, x0:x1 + tw]
    if area.shape[0] < th or area.shape[1] < tw:
        return None, 0.0, 0.0
    try:
        res = cv2.matchTemplate(area, tmpl, cv2.TM_SQDIFF, mask=tmsk)
    except cv2.error:
        return None, 0.0, 0.0
    res = np.nan_to_num(res, nan=np.inf, posinf=np.inf)
    if bias > 0 and res.size > 1:
        # Prefer the middle. Without this the winner can sit in the far corner of the search
        # window, which is how one bad frame teleports the track a body-length sideways and
        # strands it somewhere it will then happily sit for the rest of the stage.
        gh, gw = res.shape
        yy, xx = np.mgrid[0:gh, 0:gw]
        r2 = (((xx - (gw - 1) / 2.0) / max(1.0, (gw - 1) / 2.0)) ** 2 +
              ((yy - (gh - 1) / 2.0) / max(1.0, (gh - 1) / 2.0)) ** 2)
        res = res * (1.0 + bias * r2).astype(res.dtype)
    mn, _mx, loc, _ml = cv2.minMaxLoc(res)
    n = float(np.count_nonzero(tmsk)) * 3.0
    if n < 1.0 or not np.isfinite(mn):
        return None, 0.0, 0.0
    rms = float(np.sqrt(max(0.0, mn) / n))          # mean channel error, 0..255
    # How much better the winner is than the ground around it. On a person this is a sharp
    # minimum; on bare gravel every position scores about the same, and a flat field of
    # mediocre scores still has a "best" one - which is exactly how a track comes to sit on
    # an empty patch of stones insisting it can see the shooter.
    ok = np.isfinite(res)
    typ = float(np.sqrt(max(1e-6, np.percentile(res[ok], 25)) / n)) if ok.any() else rms
    stand = typ / max(1e-3, rms)
    return (x0 + loc[0] + tw / 2.0, y0 + loc[1] + th / 2.0), max(0.0, 1.0 - rms / 40.0), stand



def _movers(d: np.ndarray, pw: int, ph: int, thr: int = 14) -> List[dict]:
    """What is moving, and how hard.

    This asks the one question that matters once the shooter is known: in a perimeter around
    them, what is moving fast? It compares two frames a third of a second apart and nothing
    else - no model of the empty bay - so what the shooter is wearing stops mattering
    entirely. That was the whole trouble: against a background model, a black shirt on grey
    gravel is darker-but-the-same-colour, which is also the definition of a shadow, so it was
    being thrown away and the only thing left to follow was the RO.

    A blob covers both where the shooter was and where they are, so it runs larger than a
    body and the bounds here are correspondingly loose. Where exactly in it they are now is
    settled afterwards, from the current frame.
    """
    m = (d > thr).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8))
    n, lbl, st, cen = cv2.connectedComponentsWithStats(m, 8)
    out: List[dict] = []
    floor = max(40.0, 0.10 * pw * ph)
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if area < floor or area > 30.0 * pw * ph:
            continue
        if w > 9.0 * pw or h > 9.0 * ph:
            continue                       # the whole frame shifting is not a person
        sub = d[y:y + h, x:x + w]
        piece = lbl[y:y + h, x:x + w] == i
        energy = float(sub[piece].sum())
        out.append(dict(c=(float(cen[i][0]), float(cen[i][1])), box=(x, y, w, h),
                        area=area, energy=energy, mean=float(sub[piece].mean())))
    return out



def _split(sub: np.ndarray, pw: int, ph: int):
    """Cut a lump at its narrow waists, the way touching objects are normally separated."""
    m = (sub.astype(np.uint8)) * 255
    dist = cv2.distanceTransform(m, cv2.DIST_L2, 3)
    if dist.max() < 2.0:
        return []
    seeds = (dist > 0.55 * dist.max()).astype(np.uint8)
    n, lbl = cv2.connectedComponents(seeds)
    if n <= 2:                       # one core: one person, nothing to cut
        return []
    out = []
    for j in range(1, n):
        ys, xs = np.where(lbl == j)
        if len(xs) < 4:
            continue
        cx, cy = float(xs.mean()), float(ys.mean())
        x0 = int(np.clip(cx - pw / 2, 0, max(0, m.shape[1] - 1)))
        y0 = int(np.clip(cy - ph / 2, 0, max(0, m.shape[0] - 1)))
        w0 = int(min(pw, m.shape[1] - x0))
        h0 = int(min(ph, m.shape[0] - y0))
        if w0 < 3 or h0 < 3:
            continue
        out.append((x0, y0, w0, h0, int((m[y0:y0 + h0, x0:x0 + w0] > 0).sum())))
    return out



def track_topdown(path: str, t_start: float, t_end: float, seed: Box, seed_t: Optional[float] = None,
                  progress: Optional[Callable[[float, str], None]] = None,
                  fps: float = 12.0, max_gap: float = 2.5,
                  sizes: Optional[List[float]] = None,
                  known: Optional[np.ndarray] = None,
                  learned: Optional[List[np.ndarray]] = None) -> List[Tuple[float, float, float]]:
    """Trace the shooter from t_start to t_end, running forwards AND backwards from the seed.

    Detection-led rather than colour-led. Each frame the shooter is chosen from the
    person-shaped lumps that stand out from the empty bay, scored on where they are expected
    to be, how person-sized they are, and how much they look like the shooter did a moment
    ago. The colour histogram this replaced had no notion of shape, so a bright line of fault
    tape - large, high contrast, permanently there - could outscore the shooter and keep the
    track for the rest of the run.
    """
    info = probe(path)
    use_fps = min(fps, info.fps)
    seed_t = t_start if seed_t is None else min(max(seed_t, t_start), t_end)
    frames, times = [], []
    for t, f in iter_frames(path, t_start, t_end, width=WORK_W, fps=use_fps, src_fps=info.fps):
        frames.append(f)
        times.append(t)
        if progress and len(frames) % 20 == 0:
            progress(0.35 * (t - t_start) / max(1e-6, t_end - t_start), _tr("Reading video (top-down)"))
    if not frames:
        return []
    H, W = frames[0].shape[:2]
    shifts = _drift([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frames])
    pick = np.linspace(0, len(frames) - 1, min(60, len(frames))).astype(int)
    bg = np.median(np.stack([_warp(frames[k], *shifts[k]) for k in pick]), axis=0).astype(np.uint8)

    sx, sy, sw, sh = seed
    pw, ph = max(8, int(sw * W)), max(8, int(sh * H))
    if sizes:                                  # a measured shooter height beats the drawn box
        hint = max(8, int(float(np.median(sizes)) * H))
        ph = int(0.5 * ph + 0.5 * hint)
        pw = max(8, int(ph * 0.72))
    k0 = int(np.argmin([abs(t - seed_t) for t in times]))
    dx0, dy0 = shifts[k0]
    seed_xy = (sx * W - dx0 + pw / 2, sy * H - dy0 + ph / 2)

    # The colours the shooter wore, kept as a score over the lumps above rather than as a
    # dense map. As a dense map it decided *where* the shooter was and could be won by a
    # large bright thing that is not a person; as a score it only decides *which* person-
    # shaped lump is ours, which is what it is actually good at.
    f0 = _warp(frames[k0], dx0, dy0)
    lab0 = cv2.cvtColor(f0, cv2.COLOR_BGR2LAB)
    bg_lab = cv2.cvtColor(bg, cv2.COLOR_BGR2LAB)
    fg0 = _foreground(lab0, bg_lab)
    bx0, by0 = int(seed_xy[0] - pw / 2), int(seed_xy[1] - ph / 2)
    inside = np.zeros((H, W), np.uint8)
    inside[max(0, by0):by0 + ph, max(0, bx0):bx0 + pw] = 255
    own_m = cv2.bitwise_and(fg0, inside)
    if cv2.countNonZero(own_m) < 12:
        own_m = inside
    own0 = _hist(lab0, own_m)
    # What is already known about this shooter, from the stages they have been tracked on
    # before. They wear the same thing all day, so last stage's colours are this stage's:
    # it is blended in rather than replacing what this frame says, because the light at this
    # bay is this bay's.
    if known is not None and known.size == own0.size:
        k = known.reshape(own0.shape).astype(np.float32)
        tot = float(k.sum())
        if tot > 1e-9:
            own0 = 0.6 * own0 + 0.4 * (k / tot)
    others0 = _hist(lab0, cv2.bitwise_and(fg0, cv2.bitwise_not(inside))) + 1e-4
    ratio0 = _ratio(own0, others0)
    if learned is not None:
        learned.append(own0.copy())
    # How strongly the shooter's own pixels answer to their own colour model. Every candidate
    # from here on is measured against this one number, taken from the person who was pointed
    # at, so the bar cannot drift along with the track.
    _bp0 = _backproject(lab0, ratio0)
    _sb = _bp0[max(0, by0):by0 + ph, max(0, bx0):bx0 + pw]
    bp_seed = float(_sb.mean()) if _sb.size else 0.0

    done = [0]
    total = max(1, len(frames))

    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    # Half a second of baseline: at twelve frames a second, consecutive frames are 83 ms
    # apart and a shooter can be momentarily still between strides, which left whole
    # stretches with nothing moving at all. Over a third of a second a walk is unmistakable
    # and a sprint is enormous.
    lag = max(2, int(round(0.33 * use_fps)))

    warped_gray: dict = {}

    def grays_a(i: int) -> np.ndarray:
        if i not in warped_gray:
            warped_gray[i] = cv2.cvtColor(_warp(frames[i], *shifts[i]), cv2.COLOR_BGR2GRAY)
        return warped_gray[i]

    def run(order: List[int]) -> List[Tuple[float, float, float]]:
        cx, cy = seed_xy
        vx = vy = 0.0
        ratio = ratio0            # locked to the shooter, never drifted
        sx0 = int(np.clip(seed_xy[0] - pw / 2, 0, max(0, W - pw)))
        sy0 = int(np.clip(seed_xy[1] - ph / 2, 0, max(0, H - ph)))
        tmpl0 = _warp(frames[k0], dx0, dy0)[sy0:sy0 + ph, sx0:sx0 + pw].copy()
        if tmpl0.shape[0] < 4 or tmpl0.shape[1] < 4:
            tmpl0 = None
        tmpl = None if tmpl0 is None else tmpl0.copy()
        # Which pixels of that patch are the shooter rather than the ground under them.
        tmsk0 = None
        if tmpl0 is not None:
            m = own_m[sy0:sy0 + ph, sx0:sx0 + pw]
            if m.shape != tmpl0.shape[:2]:
                m = np.zeros(tmpl0.shape[:2], np.uint8)
            if cv2.countNonZero(m) >= 10:
                m = cv2.dilate(m, np.ones((3, 3), np.uint8))
            else:
                # Nothing inside the box stood out from the empty bay - a shooter in the same
                # grey as the gravel, a box drawn mostly around ground, a bay that never looks
                # empty because somebody stands in it the whole time. Comparing the whole patch
                # is weaker than comparing a body, but it is a great deal better than refusing
                # to track at all, which is what this used to do.
                m = np.full(tmpl0.shape[:2], 255, np.uint8)
                applog.warn("topdown: nothing stood out inside the box; matching the whole patch")
            tmsk0 = cv2.merge([m, m, m])
        applog.step("topdown seeded", box=f"{pw}x{ph}", at=f"{seed_xy[0]:.0f},{seed_xy[1]:.0f}",
                    frames=len(frames), masked=tmsk0 is not None)
        # What a good match actually looks like on this clip, measured rather than assumed:
        # the shooter against themselves half a second on. Bright gravel and deep shade score
        # very differently, so a fixed number is right on one bay and wrong on the next.
        hold_q, move_q = 0.30, 0.25
        if tmsk0 is not None:
            kr = int(np.clip(k0 + max(1, int(0.5 * use_fps)), 0, len(frames) - 1))
            _p, qr, _sr = _mmatch(_warp(frames[kr], *shifts[kr]), tmpl0, tmsk0,
                             sx0 - pw, sy0 - ph, sx0 + pw, sy0 + ph)
            if qr > 0.2:
                hold_q, move_q = HOLD_FRAC * qr, MOVE_FRAC * qr
        back = order[0] > order[-1] if len(order) > 1 else False
        miss = 0
        prev_t = None
        out: List[Tuple[float, float, float]] = []
        for k in order:
            t = times[k]
            dt = abs(t - prev_t) if prev_t is not None else 0.0
            prev_t = t
            # Coasting decays towards standing still: a shooter who cannot be seen moving has
            # usually stopped, and extrapolating at full speed walks the track off the frame.
            damp = 0.55 ** miss
            px = float(np.clip(cx + vx * dt * damp, 0, W - 1))
            py = float(np.clip(cy + vy * dt * damp, 0, H - 1))
            # The perimeter: how far they could have got, plus a body. Nothing outside it is
            # even considered, so a mover across the bay cannot take the track.
            step = 3.4 * max(pw, ph) * dt
            reach = max(0.8 * max(pw, ph), step) * (1.0 + 0.6 * miss)
            pad = int(reach + 1.6 * max(pw, ph))
            rx0 = int(np.clip(px - pad, 0, max(0, W - 8)))
            ry0 = int(np.clip(py - pad, 0, max(0, H - 8)))
            rx1 = int(np.clip(px + pad, rx0 + 8, W))
            ry1 = int(np.clip(py + pad, ry0 + 8, H))

            fa = _warp(frames[k], *shifts[k])
            sub = fa[ry0:ry1, rx0:rx1]
            lab = cv2.cvtColor(sub, cv2.COLOR_BGR2LAB)
            bp = _backproject(lab, ratio)
            lpx, lpy = px - rx0, py - ry0          # the prediction, in this window

            # 1. Is the shooter still where we left them? Look only at the small patch of
            #    ground they were standing on. This is what makes a stationary shooter work:
            #    they are not moving, so nothing finds them, and the right answer is that
            #    they have not gone anywhere. It is also what makes the RO harmless - he can
            #    walk right into the box and the shooter is still the thing in it that looks
            #    like the shooter, so the point does not move.
            held = False
            if tmpl is not None and tmsk0 is not None:
                near = max(0.7 * max(pw, ph), 0.45 * reach)
                hit, qual, stand = _mmatch(fa, tmpl, tmsk0,
                                           int(px - pw / 2 - near), int(py - ph / 2 - near),
                                           int(px - pw / 2 + near), int(py - ph / 2 + near),
                                           bias=0.9)
                if hit is not None and qual >= hold_q and stand >= STAND_MIN:
                    nx, ny = hit
                    if dt > 0:
                        vx = 0.6 * vx + 0.4 * (nx - cx) / dt
                        vy = 0.6 * vy + 0.4 * (ny - cy) / dt
                    cx, cy, miss, held = nx, ny, 0, True

            # 2. They are no longer on that spot, so they moved OUT of it. Only now is the
            #    wider perimeter searched, and only for something that still looks like them:
            #    movement says where to look, appearance says which of it is ours. Without
            #    that second half the RO wins every time the shooter stands still to shoot,
            #    because then he is the only thing moving.
            if not held:
                kb = int(np.clip(k + lag if back else k - lag, 0, len(frames) - 1))
                best, score = None, -1e9
                if kb != k:
                    ga = grays_a(k)[ry0:ry1, rx0:rx1]
                    gb = grays_a(kb)[ry0:ry1, rx0:rx1]
                    if ga.shape == gb.shape and ga.size:
                        d = cv2.absdiff(ga, gb)
                        for mv in _movers(d, pw, ph):
                            dist = float(np.hypot(mv["c"][0] - lpx, mv["c"][1] - lpy))
                            if dist > reach + 1.2 * max(pw, ph):
                                continue
                            bx, by, bw, bh = mv["box"]
                            pos, q, st2 = _mmatch(fa, tmpl, tmsk0, rx0 + bx, ry0 + by,
                                             rx0 + bx + bw, ry0 + by + bh)
                            if pos is None or q < move_q or st2 < STAND_MIN:
                                continue              # moving, but not the shooter
                            pos = (pos[0] - rx0, pos[1] - ry0)
                            sc = 2.4 * q + 0.35 * float(np.log1p(mv["energy"]))
                            sc -= 1.6 * (dist / max(1.0, reach)) ** 2
                            if sc > score:
                                score, best = sc, (mv, pos)
                if best is not None:
                    miss = 0
                    mv, pos = best
                    nx, ny = pos[0] + rx0, pos[1] + ry0
                    heights.append(min(1.0, max(mv["box"][3], ph) / float(H)))
                    if dt > 0:
                        vx = 0.6 * vx + 0.4 * (nx - cx) / dt
                        vy = 0.6 * vy + 0.4 * (ny - cy) / dt
                    cx, cy = nx, ny
                else:
                    # Nothing that looks like them is moving anywhere near. A shooter does not
                    # vanish, so this is someone standing still: stay put rather than go
                    # hunting, which is how a track ends up on whoever else is in frame.
                    miss += 1
                    if dt and miss * dt > max_gap:
                        break
                    cx, cy = px, py

            sdx, sdy = shifts[k]
            out.append((t, float(np.clip((cx + sdx) / W, 0, 1)),
                        float(np.clip((cy + sdy) / H, 0, 1))))
            done[0] += 1
            if progress and done[0] % 10 == 0:
                progress(0.35 + 0.65 * done[0] / total, _tr("Tracking shooter (top-down)"))
        return out

    heights: List[float] = []
    applog.step("topdown track", frames=len(frames), fps=round(use_fps, 2),
                person=f"{pw}x{ph}", seed=f"{seed_xy[0]:.0f},{seed_xy[1]:.0f}")
    applog.step("topdown range", lo=f"{t_start:.2f}", hi=f"{t_end:.2f}", frames=len(frames),
                work=f"{W}x{H}", fps=f"{use_fps:.1f}")
    fwd = run(list(range(k0, len(frames)), ))
    back = run(list(range(k0, -1, -1)))
    # The caller measures the shooter's on-screen height from this, to size the trace and
    # to look for the draw in the right place, so it must come back filled.
    if sizes is not None:
        sizes.append(float(np.median(heights)) if heights else ph / float(H))
    applog.step("topdown done", points=len(fwd) + len(back), detected=len(heights))
    seen = {}
    for t, x, y in back + fwd:                 # forwards wins where both ran (the seed frame)
        seen[round(t, 4)] = (t, x, y)
    return _despike([seen[k] for k in sorted(seen)])


def _despike(pts: List[Tuple[float, float, float]], win: int = 5
             ) -> List[Tuple[float, float, float]]:
    """Take out the one-frame jumps.

    A median over a short window, not an average: averaging would round off the real
    corners of someone moving through a stage, while a median leaves a steady walk and a
    sharp turn alone and removes exactly the lone frame that disagrees with both sides.
    """
    if len(pts) < win:
        return pts
    ts = [p[0] for p in pts]
    xs = np.array([p[1] for p in pts], dtype=np.float64)
    ys = np.array([p[2] for p in pts], dtype=np.float64)
    h = win // 2
    mx = np.array([np.median(xs[max(0, i - h):i + h + 1]) for i in range(len(xs))])
    my = np.array([np.median(ys[max(0, i - h):i + h + 1]) for i in range(len(ys))])
    return [(ts[i], float(mx[i]), float(my[i])) for i in range(len(ts))]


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
