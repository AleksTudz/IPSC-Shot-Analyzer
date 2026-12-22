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

from . import applog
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


def _detections(mask: np.ndarray, pw: int, ph: int) -> List[dict]:
    """Person-shaped lumps in the foreground.

    Shape is what separates a shooter from the things that used to steal the track. A fault
    line tape, a barrier edge or a mis-aligned shadow is long, thin and nearly solid; a person
    seen from above is a compact lump roughly as wide as they are tall. Rejecting on shape
    costs nothing and throws away exactly the distractors that a colour histogram loves.
    """
    n, _lbl, st, cen = cv2.connectedComponentsWithStats(mask, 8)
    out: List[dict] = []
    amin, amax = 0.12 * pw * ph, 9.0 * pw * ph
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if not (amin <= area <= amax):
            continue
        if w < 0.35 * pw or h < 0.35 * ph or w > 4.5 * pw or h > 4.5 * ph:
            continue
        fill = area / float(max(1, w * h))
        if fill < 0.22:                       # a sprawling line, not a body
            continue
        asp = w / float(max(1, h))
        if asp > 3.0 or asp < 0.25:           # a tape edge or a bar
            continue
        whole = dict(c=(float(cen[i][0]), float(cen[i][1])), box=(x, y, w, h),
                     area=area, fill=fill)
        # Two people standing a stride apart arrive as one lump, and its centre is a point
        # where nobody is. Where the lump is plainly bigger than a body, the waist between
        # them is found and each side offered separately, so the tracker chooses a person
        # rather than the midpoint of a crowd.
        parts = _split(_lbl[y:y + h, x:x + w] == i, pw, ph) if area > 1.8 * pw * ph else []
        if parts:
            for (sx, sy, sw, sh, sa) in parts:
                out.append(dict(c=(x + sx + sw / 2.0, y + sy + sh / 2.0),
                                box=(x + sx, y + sy, sw, sh), area=sa,
                                fill=sa / float(max(1, sw * sh))))
        out.append(whole)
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


def _match(frame: np.ndarray, tmpl: np.ndarray, px: float, py: float, reach: float):
    """Find the shooter's own pixels again, near where they were.

    This is what holds a stationary shooter. Standing on the mark they stop differing from
    the empty bay and vanish from any background difference - but their pixels are still
    there, and still theirs. A local match keeps the lock through the whole stand, and the
    moment they move the patch moves with them.
    """
    H, W = frame.shape[:2]
    th, tw = tmpl.shape[:2]
    pad = int(max(8.0, reach))
    x0 = int(np.clip(px - tw / 2 - pad, 0, max(0, W - tw)))
    y0 = int(np.clip(py - th / 2 - pad, 0, max(0, H - th)))
    x1 = int(np.clip(px + tw / 2 + pad, tw, W))
    y1 = int(np.clip(py + th / 2 + pad, th, H))
    roi = frame[y0:y1, x0:x1]
    if roi.shape[0] < th or roi.shape[1] < tw:
        return None, -1.0
    r = cv2.matchTemplate(roi, tmpl, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(r)
    return (x0 + loc[0] + tw / 2.0, y0 + loc[1] + th / 2.0), float(mx)


def _activity(cur: np.ndarray, prev: Optional[np.ndarray], cx: float, cy: float,
              pw: int, ph: int) -> float:
    """How much the pixels inside the border are shifting, 0..1.

    A shooter standing on the mark still moves - they extend their arms and shoot, they
    turn. That local change is what says a person is there, when a background difference
    says nothing at all.
    """
    if prev is None:
        return 0.0
    H, W = cur.shape[:2]
    x0, y0 = int(np.clip(cx - pw, 0, W - 2)), int(np.clip(cy - ph, 0, H - 2))
    x1, y1 = int(np.clip(cx + pw, x0 + 2, W)), int(np.clip(cy + ph, y0 + 2, H))
    a = cur[y0:y1, x0:x1].astype(np.int16)
    b = prev[y0:y1, x0:x1].astype(np.int16)
    if a.shape != b.shape or a.size == 0:
        return 0.0
    return float(np.clip(np.abs(a - b).mean() / 24.0, 0.0, 1.0))


def _refine(d: dict, mask: np.ndarray, bp: np.ndarray, pw: int, ph: int,
            px: Optional[float] = None, py: Optional[float] = None) -> Tuple[float, float]:
    """Where in the lump the shooter actually is.

    The lump's own centroid is not the shooter. It is dragged down-shadow, and when the RO
    closes to within a body length the two merge into one lump whose centroid sits between
    them - which is most of the error that was left. Weighting by how much each pixel looks
    like the shooter pulls the point onto the shooter and off both the shadow and the RO.
    """
    x, y, w, h = d["box"]
    sub_m = mask[max(0, y):y + h, max(0, x):x + w]
    sub_b = bp[max(0, y):y + h, max(0, x):x + w]
    if sub_m.size == 0 or sub_b.size == 0:
        return d["c"]
    wgt = (sub_m.astype(np.float32) / 255.0) * (sub_b.astype(np.float32) / 255.0) ** 2
    if px is not None and py is not None:
        # Two people a stride apart come through as one lump, and when they are dressed alike
        # nothing inside that lump says which half is the shooter. Where they were a moment
        # ago does: the half nearer the prediction wins. Without this the RO - who is the one
        # still walking, so the brighter half of the lump - takes the track every time.
        gy, gx = np.mgrid[0:wgt.shape[0], 0:wgt.shape[1]]
        wgt = wgt * np.exp(-0.5 * (((gx + x - px) / max(4.0, pw * 0.9)) ** 2 +
                                   ((gy + y - py) / max(4.0, ph * 0.9)) ** 2)).astype(np.float32)
    tot = float(wgt.sum())
    if tot < 1e-3:
        return d["c"]
    # One person, not two. When the lump is bigger than a body - the RO standing alongside,
    # or a shooter who has stood still long enough to be half-absorbed into the empty bay -
    # the best body-sized window inside it is found first, so the centre lands on one person
    # instead of between them.
    kw, kh = max(3, min(pw, wgt.shape[1])), max(3, min(ph, wgt.shape[0]))
    if wgt.shape[0] > kh + 2 or wgt.shape[1] > kw + 2:
        dens = cv2.boxFilter(wgt, -1, (kw, kh), normalize=False)
        _, _, _, mx = cv2.minMaxLoc(dens)
        ox = int(np.clip(mx[0] - kw // 2, 0, max(0, wgt.shape[1] - kw)))
        oy = int(np.clip(mx[1] - kh // 2, 0, max(0, wgt.shape[0] - kh)))
        win = wgt[oy:oy + kh, ox:ox + kw]
        if float(win.sum()) > 1e-3:
            wgt = np.zeros_like(wgt)
            wgt[oy:oy + kh, ox:ox + kw] = win
            tot = float(wgt.sum())
    ys, xs = np.mgrid[0:wgt.shape[0], 0:wgt.shape[1]]
    cx = x + float((xs * wgt).sum() / tot)
    cy = y + float((ys * wgt).sum() / tot)
    # never let the refinement wander outside the lump it came from
    return (float(np.clip(cx, x, x + w)), float(np.clip(cy, y, y + h)))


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
            progress(0.35 * (t - t_start) / max(1e-6, t_end - t_start), "Reading video (top-down)")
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
        last_live = times[k0]
        prev_fa = None
        miss = 0
        prev_t = None
        out: List[Tuple[float, float, float]] = []
        for k in order:
            t = times[k]
            dt = abs(t - prev_t) if prev_t is not None else 0.0
            prev_t = t
            # Coasting decays towards standing still. A shooter who disappears has usually
            # stopped or stepped behind a wall; extrapolating at full speed walks the track
            # off the frame and out of reach of any detection that could recover it.
            damp = 0.55 ** miss
            px = float(np.clip(cx + vx * dt * damp, 0, W - 1))
            py = float(np.clip(cy + vy * dt * damp, 0, H - 1))
            # How far the shooter could have got since the last frame. A body is about 1.8 m,
            # so a 5 m/s sprint is well under one body length per frame; the radius says so,
            # and widens only while the track is lost.
            step = 3.4 * max(pw, ph) * dt
            reach = max(0.8 * max(pw, ph), step) * (1.0 + 0.6 * miss)

            # Only the pixels around the shooter are looked at. Once we know where they are,
            # the rest of the bay has nothing to say - and more than that, looking at it is
            # what gave a line of tape or a graphic on the far side of the frame the chance to
            # win at all. A window that travels with the shooter cannot be stolen from a
            # distance, and costs a fraction of the work.
            pad = int(reach + 1.6 * max(pw, ph))
            rx0 = int(np.clip(px - pad, 0, max(0, W - 8)))
            ry0 = int(np.clip(py - pad, 0, max(0, H - 8)))
            rx1 = int(np.clip(px + pad, rx0 + 8, W))
            ry1 = int(np.clip(py + pad, ry0 + 8, H))

            fa = _warp(frames[k], *shifts[k])
            was_fa, prev_fa = prev_fa, fa
            sub = fa[ry0:ry1, rx0:rx1]
            lab = cv2.cvtColor(sub, cv2.COLOR_BGR2LAB)
            mk = _foreground(lab, bg_lab[ry0:ry1, rx0:rx1])
            bp = _backproject(lab, ratio)

            # Where the shooter's own pixels turned up. This does not pick the answer on its
            # own - gravel matches gravel - but it is the only thing that can tell two people
            # apart when they are dressed alike, so it weighs heavily on which lump is ours.
            hit, qual = (None, -1.0)
            if tmpl is not None:
                hit, qual = _match(fa, tmpl, px, py, reach)
            hl = (hit[0] - rx0, hit[1] - ry0) if hit is not None else None

            # Person-shaped lumps decide *who*: shape is the only test here that a line of
            # fault tape or a drawn-on graphic cannot pass, however much it moves.
            lpx, lpy = px - rx0, py - ry0
            best, score = None, -1e9
            for d in _detections(mk, pw, ph):
                dist = float(np.hypot(d["c"][0] - lpx, d["c"][1] - lpy))
                if dist > reach:
                    continue
                sc = -2.0 * (dist / reach) ** 2 + 0.6 * d["fill"]
                sc -= 0.8 * abs(float(np.log(max(1e-3, d["area"] / float(pw * ph)))))
                x, y, w, h = d["box"]
                sb = bp[max(0, y):y + h, max(0, x):x + w]
                d["bpm"] = float(sb.mean()) if sb.size else 0.0
                sc += 1.6 * d["bpm"] / 255.0
                if tmpl is not None:
                    patch = sub[max(0, y):y + h, max(0, x):x + w]
                    if patch.shape[0] > 3 and patch.shape[1] > 3:
                        q = cv2.resize(patch, (tmpl.shape[1], tmpl.shape[0]))
                        sc += 1.4 * float(cv2.matchTemplate(q, tmpl, cv2.TM_CCOEFF_NORMED).ravel()[0])
                if hl is not None and qual > 0.3:
                    dh = float(np.hypot(d["c"][0] - hl[0], d["c"][1] - hl[1]))
                    sc += 3.0 * qual * float(np.exp(-0.5 * (dh / max(6.0, pw)) ** 2))
                if sc > score:
                    score, best = sc, d
            # A lump that looks nothing like the shooter is somebody else.
            # Judged against the shooter as they were identified, not against a running
            # average of whatever has been accepted since - which is a moving target, and
            # moves fastest in exactly the frames where it is already going wrong. Somebody in
            # a different colour walking into the window is somebody else.
            if best is not None and bp_seed > 0 and best.get("bpm", 0.0) < 0.45 * bp_seed:
                best = None
            # The patch can veto. When the shooter stands on the mark they stop differing from
            # the empty bay, so the only lump left is the RO walking up behind - and if the two
            # are dressed alike nothing else can tell them apart.
            if best is not None and hl is not None and qual >= 0.5:
                if float(np.hypot(best["c"][0] - hl[0], best["c"][1] - hl[1])) > 1.5 * max(pw, ph):
                    best = None

            if best is not None:
                miss = 0
                last_live = t
                heights.append(min(1.0, best["box"][3] / float(H)))
                lx, ly = _refine(best, mk, bp, pw, ph, lpx, lpy)
                nx, ny = lx + rx0, ly + ry0
                if dt > 0:
                    vx = 0.6 * vx + 0.4 * (nx - cx) / dt
                    vy = 0.6 * vy + 0.4 * (ny - cy) / dt
                cx, cy = nx, ny
                gx = int(np.clip(cx - pw / 2, 0, max(0, W - pw)))
                gy = int(np.clip(cy - ph / 2, 0, max(0, H - ph)))
                # The running patch may follow them turning on the spot, but it is only ever
                # a light gloss on the one taken from the shooter, and the original is what is
                # kept. A patch that is allowed to become whatever it last matched will
                # eventually match anything.
                q = fa[gy:gy + ph, gx:gx + pw]
                if tmpl is not None and q.shape[:2] == tmpl.shape[:2]:
                    tmpl = cv2.addWeighted(tmpl0, 0.75, q, 0.25, 0)
                # Nothing is learned from the frame. The shooter was identified once and does
                # not change clothes during a thirty second run, so the model that says who
                # they are stays the one taken from them. Letting it drift a little each frame
                # is exactly how a track walks onto the RO: a few frames where he is in the
                # window, a little of his red in the model, and from there he fits better than
                # the shooter does.
            else:
                # No lump: either they are behind something, or they are standing on the mark
                # and no longer differ from the empty bay at all. Their own pixels are still
                # there, so the patch is matched locally - but only where something is
                # actually happening, because gravel matches gravel and a patch allowed to
                # settle on the ground sits there for the rest of the run.
                took = False
                if tmpl is not None and hit is not None and qual >= 0.45:
                    act = _activity(fa, was_fa, hit[0], hit[1], pw, ph)
                    if act > 0.035 or abs(t - last_live) < 1.2:
                        if act > 0.035:
                            last_live = t
                        nx, ny = hit
                        if dt > 0:
                            vx = 0.6 * vx + 0.4 * (nx - cx) / dt
                            vy = 0.6 * vy + 0.4 * (ny - cy) / dt
                        cx, cy, miss, took = nx, ny, 0, True
                if not took:
                    miss += 1
                    if dt and miss * dt > max_gap:
                        break
                    cx, cy = px, py
            sdx, sdy = shifts[k]
            out.append((t, float(np.clip((cx + sdx) / W, 0, 1)),
                        float(np.clip((cy + sdy) / H, 0, 1))))
            done[0] += 1
            if progress and done[0] % 10 == 0:
                progress(0.35 + 0.65 * done[0] / total, "Tracking shooter (top-down)")
        return out

    heights: List[float] = []
    applog.step("topdown track", frames=len(frames), fps=round(use_fps, 2),
                person=f"{pw}x{ph}", seed=f"{seed_xy[0]:.0f},{seed_xy[1]:.0f}")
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
