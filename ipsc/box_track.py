"""Follow whatever is inside the box the user drew, by what it is made of.

The previous approach matched a fixed patch of pixels taken at the moment the box was drawn.
Seen from above a shooter turns on the spot - that is most of what they do - and a patch of a
person facing north matches a person facing east hardly at all, so the trace let go the first
time they moved properly and then either sat on the gravel or jumped to something else.

What does not change when somebody turns is what they are made of: the proportions of the
colours in the box, and roughly how much of the frame they take up. That is what is followed
here. The colour model is built from the pixels inside the box that are *unlike* the ground
immediately around it, so a generous box drawn with plenty of gravel in it still describes the
person rather than the bay. Each frame the model is projected back onto a window around the
last known position, giving a map of "how much does this pixel look like the shooter", and the
densest blob of that map inside the window is where they now are.

Movement is used as a second opinion rather than the main signal: in a tight perimeter the
shooter is usually the only thing moving quickly, but they also stand still to shoot, so
movement can confirm a candidate and must never be required.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import cv2
import numpy as np

from .i18n import tr as _tr
from . import applog, faultlines
from .media import iter_frames, probe

WORK_W = 960
FPS = 12.0
HB, SB = 24, 16          # hue and saturation bins: enough to tell shirts apart, coarse
                         # enough that shade and camera noise do not split one colour in two

# How far the perimeter may ever open up when the shooter is not being found. Each miss used
# to widen it by half again with nothing stopping it, so after a second or so of not finding
# them the "perimeter" was the whole frame, and the trace settled on whatever bright thing the
# bay happened to contain - a sand pile, a berm, a white target stand. A person who cannot be
# found has not moved to the far side of the stage: they are behind something, or standing
# still in shade. The search stays where they were.
MAX_GROW = 2.5


def _hsv(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)


def _ring(shape: Tuple[int, int], box: Tuple[int, int, int, int], grow: float = 1.8):
    """A mask of the ground just outside the box, and one of the box itself."""
    h, w = shape
    x, y, bw, bh = box
    gx, gy = int(bw * (grow - 1) / 2), int(bh * (grow - 1) / 2)
    outer = np.zeros((h, w), np.uint8)
    cv2.rectangle(outer, (max(0, x - gx), max(0, y - gy)),
                  (min(w, x + bw + gx), min(h, y + bh + gy)), 255, -1)
    inner = np.zeros((h, w), np.uint8)
    cv2.rectangle(inner, (x, y), (min(w, x + bw), min(h, y + bh)), 255, -1)
    return cv2.subtract(outer, inner), inner


def scene_colours(frames: List[np.ndarray]) -> np.ndarray:
    """How common each colour is in the bay as a whole.

    Whatever the ground is made of - gravel, grass, sand, concrete - it covers most of every
    frame, so it dominates this histogram. Dividing the box's colours by it afterwards makes
    the model uninterested in exactly the colours there is most of, which are the ones that
    cannot distinguish a person from the ground they are standing on. The ring around the box
    alone was not enough: in a bay that is gravel from edge to edge, the ring is gravel and so
    is much of the box, and some grey survived into the model.
    """
    acc = np.zeros((HB, SB), np.float32)
    for f in frames:
        acc += cv2.calcHist([_hsv(f)], [0, 1], None, [HB, SB], [0, 180, 0, 256])
    return acc / max(1e-6, acc.sum())


def model_of(frame: np.ndarray, box: Tuple[int, int, int, int],
             scene: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    """What the thing in the box is made of: colours common in it and rare everywhere else.

    Every histogram is normalised to proportions first, so the different areas being compared
    do not matter. The box's colours are then divided by what surrounds it and by what the
    whole bay is made of, which leaves the colours that belong to the person.
    """
    hsv = _hsv(frame)
    ring, inner = _ring(frame.shape[:2], box)
    if cv2.countNonZero(inner) < 20:
        return None
    rng = [0, 180, 0, 256]
    hi = cv2.calcHist([hsv], [0, 1], inner, [HB, SB], rng)
    ho = cv2.calcHist([hsv], [0, 1], ring, [HB, SB], rng)
    hi /= max(1e-6, hi.sum())
    ho /= max(1e-6, ho.sum())
    bg = 0.65 * ho + 0.35 * (scene if scene is not None else ho)
    m = hi / (bg + hi.mean() * 0.35 + 1e-6)
    m[hi < hi.max() * 0.02] = 0.0                 # colours barely present are noise
    if m.max() <= 0:
        return None
    return (m / m.max() * 255.0).astype(np.float32)


def _bins_of(frame: np.ndarray) -> np.ndarray:
    """Every pixel's colour bin, as one integer, so clusters can be counted quickly."""
    hsv = _hsv(frame)
    hb = np.minimum((hsv[..., 0].astype(np.int32) * HB) // 180, HB - 1)
    sb = np.minimum((hsv[..., 1].astype(np.int32) * SB) // 256, SB - 1)
    return hb * SB + sb


def signature(frame: np.ndarray, model: np.ndarray, keep: np.ndarray) -> Optional[dict]:
    """What this patch is made of: how many pixels, split by colour, and each part's shape.

    A person is a few patches of colour in roughly fixed proportion - a cap is about so many
    pixels, a torso about so many more - and those proportions hold while you are looking at
    the same person, whichever way they are facing. They change abruptly when the trace slides
    onto gravel or onto somebody else, which is what makes this worth measuring: it is a way
    of noticing that the thing being followed has been swapped for another thing.
    """
    bins = _bins_of(frame)
    bp = likeness(frame, model)
    sel = bp > 96
    n = int(sel.sum())
    if n < 12:
        return None
    parts = []
    for b in keep:
        m = (bins == b) & sel
        a = int(m.sum())
        if a < 3:
            parts.append((0.0, 0.0))
            continue
        ys, xs = np.nonzero(m)
        # elongation from the spread of the cluster: a cap is round, a torso is not
        vx, vy = float(xs.var()) + 1e-3, float(ys.var()) + 1e-3
        parts.append((a / n, min(vx, vy) / max(vx, vy)))
    return dict(n=n, parts=parts)


def sig_like(a: Optional[dict], b: Optional[dict]) -> float:
    """0..1: how alike two patches are in composition and in size."""
    if not a or not b:
        return 0.0
    pa = np.array([p[0] for p in a["parts"]], np.float32)
    pb = np.array([p[0] for p in b["parts"]], np.float32)
    comp = 1.0 - 0.5 * float(np.abs(pa - pb).sum())           # shares that moved, halved
    sa = np.array([p[1] for p in a["parts"]], np.float32)
    sb_ = np.array([p[1] for p in b["parts"]], np.float32)
    shape = 1.0 - float(np.abs(sa - sb_).mean())
    size = min(a["n"], b["n"]) / max(1.0, max(a["n"], b["n"]))
    return max(0.0, 0.5 * comp + 0.2 * shape + 0.3 * size)


def likeness(frame: np.ndarray, model: np.ndarray) -> np.ndarray:
    """Per-pixel "how much does this look like the shooter", 0..255."""
    hsv = _hsv(frame)
    bp = cv2.calcBackProject([hsv], [0, 1], model, [0, 180, 0, 256], 1)
    bp = cv2.GaussianBlur(bp, (0, 0), 1.2)
    return bp


def _drift(a: np.ndarray, b: np.ndarray) -> Tuple[float, float]:
    """How far the whole picture moved between two frames - the drone, not the shooter.

    NOT currently wired into the tracker. Judging movement against the scene rather than
    against a fixed number is the right idea, and on a windy day with a drifting drone it
    will matter. But measured on the T. Asplind clip it made things worse, not better: the
    trace swapped to the Range Officer at 18s and wandered nearly twice as far overall. The
    likely reason is that that clip has the overlay burned into it, and an animating timer
    and progress bar inflate any whole-frame baseline, which raises the threshold until the
    shooter's own movement stops clearing it. Kept here to be wired in and measured again on
    raw footage, where the baseline means what it is supposed to mean.
    """
    k = 0.5                                   # the shift is a whole-frame property; half size is plenty
    sa = cv2.resize(a, (0, 0), fx=k, fy=k).astype(np.float32)
    sb = cv2.resize(b, (0, 0), fx=k, fy=k).astype(np.float32)
    try:
        (dx, dy), _resp = cv2.phaseCorrelate(sa, sb)
    except cv2.error:
        return 0.0, 0.0
    return dx / k, dy / k


def _aligned(b: np.ndarray, dx: float, dy: float) -> np.ndarray:
    """`b` slid back onto `a`, so what is left of the difference is things that actually moved."""
    if abs(dx) < 0.05 and abs(dy) < 0.05:
        return b
    m = np.float32([[1, 0, -dx], [0, 1, -dy]])
    return cv2.warpAffine(b, m, (b.shape[1], b.shape[0]), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def _window2(cx: float, cy: float, pad_x: float, pad_y: float, w: int, h: int):
    """A search window shaped like the box, not a circle."""
    x0 = int(max(0, cx - pad_x))
    y0 = int(max(0, cy - pad_y))
    x1 = int(min(w, cx + pad_x))
    y1 = int(min(h, cy + pad_y))
    return x0, y0, max(x0 + 4, x1), max(y0 + 4, y1)


# How wide the walked path is taken to be, as a fraction of the frame. The line someone
# draws is the route, not the width of a person's wanderings either side of it, so it is
# given room: a competitor steps off the line to lean round a barricade and steps back.
PATH_W = 0.075


def track_box(path: str, t_start: float, t_end: float,
              box: Tuple[float, float, float, float], seed_t: float,
              progress=None, fps: float = FPS, sizes: Optional[list] = None,
              debug: Optional[list] = None,
              area: Optional[list] = None,
              walk: Optional[list] = None) -> List[Tuple[float, float, float]]:
    """Follow the contents of `box` (normalised x, y, w, h) from seed_t, both ways.

    `area` is the shooting area inside the fault lines, as normalised corners - either one
    region or several, since a stage can have more than one place a competitor may stand. A
    competitor is always inside them, so nothing outside can be the shooter, whatever it
    looks like. It is the cheapest and hardest constraint available here: it rules out the
    berms, the spoil heaps and the bays either side before any matching is attempted.

    `walk` is the line or lines the shooter actually walks inside that area, given a width
    here. Where both are drawn the tighter of the two wins, which is the path: the area says
    where a competitor is allowed to be, the path says where they will actually go.

    Returns (time, x, y) with x and y normalised to the frame, as the old tracker did, so the
    rest of the app does not care which of the two produced the trace.
    """
    info = probe(path)
    frames: List[np.ndarray] = []
    times: List[float] = []
    for t, f in iter_frames(path, t_start, t_end, width=WORK_W, fps=fps, src_fps=info.fps):
        frames.append(f)
        times.append(t)
    if not frames:
        applog.error("box tracking: no frames between %.2f and %.2f s of %s", t_start, t_end, path)
        return []
    H, W = frames[0].shape[:2]
    k0 = int(np.argmin([abs(t - seed_t) for t in times]))

    bx, by = int(box[0] * W), int(box[1] * H)
    bw, bh = max(6, int(box[2] * W)), max(6, int(box[3] * H))
    bx, by = max(0, min(bx, W - bw)), max(0, min(by, H - bh))
    scene = scene_colours(frames[::max(1, len(frames) // 12)])
    model = model_of(frames[k0], (bx, by, bw, bh), scene)
    if model is None:
        applog.error("box tracking: the box is too small to describe (%dx%d)", bw, bh)
        return []

    # How much of the box is actually the shooter, so a generous box is not mistaken for a
    # large shooter. Everything downstream is sized from this rather than from the box.
    # The box has a shape, and that shape is information: a shooter filmed from straight
    # above is roughly as wide as they are deep, one filmed from off to the side is much
    # taller than wide. Collapsing the box to a point and a radius threw that away and made
    # the search reach too far sideways on angled footage and not far enough along the body.
    seed_bp = likeness(frames[k0], model)[by:by + bh, bx:bx + bw]
    sel = seed_bp > 96
    strong = int(sel.sum())
    area0 = float(max(60, min(strong, bw * bh)))
    if strong >= 12:
        ys, xs = np.nonzero(sel)
        wid0 = float(max(6, xs.max() - xs.min() + 1))
        hei0 = float(max(6, ys.max() - ys.min() + 1))
    else:
        wid0, hei0 = float(bw), float(bh)
    aspect0 = hei0 / max(1.0, wid0)
    # The handful of colours the person is actually made of - cap, torso, trousers - which
    # are the clusters whose sizes and shapes are then watched for sudden change.
    flat = model.reshape(-1)
    keep = np.argsort(flat)[::-1][:6]
    keep = keep[flat[keep] > flat.max() * 0.15]
    seed_sig = signature(frames[k0][by:by + bh, bx:bx + bw], model, keep)
    applog.step("box model built", box=f"{bw}x{bh}", shooter_px=strong,
                body=f"{wid0:.0f}x{hei0:.0f}", clusters=len(keep))

    grays = {}

    def gray(i: int) -> np.ndarray:
        if i not in grays:
            grays[i] = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)
        return grays[i]

    # the fault lines, as a mask in working pixels, with a little margin: the drone drifts a
    # few pixels over a run, and a competitor may stand with a foot right on the line
    area_mask = None
    regions = faultlines.regions_of(area)
    walks = faultlines.regions_of(walk, min_pts=2)      # two points is a path; three is a region
    if regions:
        area_mask = np.zeros((H, W), np.uint8)
        for poly in regions:
            cv2.fillPoly(area_mask, [np.array([[int(round(x * W)), int(round(y * H))]
                                               for x, y in poly], np.int32)], 255)
        pad = max(5, int(0.025 * W)) | 1
        area_mask = cv2.dilate(area_mask, np.ones((pad, pad), np.uint8))
    if walks:
        thick = max(7, int(PATH_W * W))
        walk_mask = np.zeros((H, W), np.uint8)
        for line in walks:
            cv2.polylines(walk_mask, [np.array([[int(round(x * W)), int(round(y * H))]
                                                for x, y in line], np.int32)],
                          False, 255, thick, lineType=cv2.LINE_8)
        # both drawn: the tighter wins, and the path is the tighter
        area_mask = walk_mask if area_mask is None else cv2.bitwise_and(area_mask, walk_mask)
    if area_mask is not None:
        applog.step("box tracking", areas=len(regions), paths=len(walks),
                    area_share=round(float((area_mask > 0).mean()), 3))

    lag = max(1, int(round(0.30 * fps)))
    total = max(1, len(frames))
    done = [0]

    def run(order: List[int]) -> List[Tuple[float, float, float]]:
        cx, cy = bx + bw / 2.0, by + bh / 2.0
        wid, hei = wid0, hei0
        vx = vy = 0.0
        miss = 0
        prev_t = None
        back = len(order) > 1 and order[0] > order[-1]
        out: List[Tuple[float, float, float]] = []
        for k in order:
            t = times[k]
            dt = abs(t - prev_t) if prev_t is not None else 0.0
            prev_t = t
            damp = 0.5 ** miss
            px = float(np.clip(cx + vx * dt * damp, 0, W - 1))
            py = float(np.clip(cy + vy * dt * damp, 0, H - 1))
            # The perimeter: a body, plus however far they could have run since the last look,
            # widened a little each time they are not found.
            # The perimeter has the box's proportions: it reaches along the body as far as
            # the body is long, and across it as far as it is wide.
            reach = 3.2 * max(wid, hei) * max(dt, 1.0 / fps)
            grow = min(MAX_GROW, 1.0 + 0.5 * miss)
            pad_x = max(1.6 * wid, reach) * grow
            pad_y = max(1.6 * hei, reach) * grow
            x0, y0, x1, y1 = _window2(px, py, pad_x, pad_y, W, H)
            sub = frames[k][y0:y1, x0:x1]
            bp = likeness(sub, model)

            # Movement is a second opinion: it lifts a candidate that is moving, and never
            # decides on its own, because a shooter standing on the mark is not moving at all.
            kb = int(np.clip(k + lag if back else k - lag, 0, len(frames) - 1))
            mv = None
            if kb != k:
                ga, gb = gray(k)[y0:y1, x0:x1], gray(kb)[y0:y1, x0:x1]
                if ga.shape == gb.shape and ga.size:
                    mv = cv2.GaussianBlur(cv2.absdiff(ga, gb), (0, 0), 2.0)

            # Motion proposes, colour disposes.
            #
            # Candidates used to come from colour alone, with movement worth a fifth of the
            # score and never allowed to decide. On a shooter in a white shirt over sunlit
            # grey gravel that cannot work: every lit stone is "the pale thing", and once the
            # trace settles on one it matches perfectly for ever, because a rock is an
            # extremely stable thing to look at. Measured on the clip that prompted this, it
            # held the shooter for nine seconds and then sat on the same patch of gravel for
            # the remaining eleven while he walked the length of the bay.
            #
            # So the question asked first is now "what moved?", and colour only chooses
            # between the things that did. A rock cannot be a candidate, because a rock does
            # not move. Nothing moved at all means the shooter is standing still to shoot,
            # and the answer is to stay where they are - not to go looking.
            best, score = None, 0.0
            if mv is not None:
                floor = max(5.0, float(np.median(mv)) * 2.5 + 3.5)
                mask = (mv >= max(floor, float(mv.max()) * 0.30)).astype(np.uint8) * 255
                mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
                n, lbl, st, cen = cv2.connectedComponentsWithStats(mask, 8)
                thr_c = max(50, int(bp.max() * 0.40))
                for i in range(1, n):
                    x, y, w, h, a = (int(v) for v in st[i])
                    # A walking person smears over where they were and where they are, so the
                    # moving region is bigger than the body and is judged loosely here. The
                    # body itself is picked out of it below, and judged strictly.
                    if a < 0.10 * area0 or a > 14.0 * area0:
                        continue
                    region = lbl[y:y + h, x:x + w] == i
                    bpr = bp[y:y + h, x:x + w]
                    piece = region & (bpr >= thr_c)
                    pa = int(piece.sum())
                    if pa < max(8, int(0.10 * area0)):
                        continue              # something moved, but none of it looks like them
                    ys_, xs_ = np.nonzero(piece)
                    # named ex/ey, not bx/bw: bx, by, bw and bh are the drawn box, closed
                    # over from the enclosing scope, and assigning them here would shadow it
                    ex0, ex1 = int(xs_.min()), int(xs_.max())
                    ey0, ey1 = int(ys_.min()), int(ys_.max())
                    ew, eh = ex1 - ex0 + 1, ey1 - ey0 + 1
                    # the centre is where the colour is, inside the thing that moved, rather
                    # than the middle of the smear - which sits between two footfalls
                    wts = bpr[piece].astype(np.float32)
                    tot = max(1e-6, float(wts.sum()))
                    ccx = x + float((xs_ * wts).sum() / tot)
                    ccy = y + float((ys_ * wts).sum() / tot)
                    look = float(bpr[piece].mean()) / 255.0
                    asp = eh / max(1.0, float(ew))
                    shape = (min(pa, area0) / max(pa, area0)) * \
                            (min(asp, aspect0) / max(asp, aspect0, 1e-3))
                    if area_mask is not None:
                        ax = int(np.clip(round(ccx + x0), 0, W - 1))
                        ay = int(np.clip(round(ccy + y0), 0, H - 1))
                        if not area_mask[ay, ax]:
                            continue        # outside the fault lines: cannot be the shooter
                    d = float(np.hypot(ccx + x0 - px, ccy + y0 - py))
                    # A leash, not a discount. Distance used to only scale the score down,
                    # and never below 0.35 of it, so something bright enough at the very edge
                    # of the window still beat the threshold and the trace jumped to it.
                    if d > max(1.6 * max(wid, hei), reach) * grow:
                        continue
                    near = 1.0 / (1.0 + (d / max(1.0, 0.5 * (pad_x + pad_y))) ** 2)
                    moving = min(1.0, float(mv[y:y + h, x:x + w][region].mean()) / 24.0)
                    s = (0.45 * look + 0.30 * shape + 0.25 * moving) * (0.35 + 0.65 * near)
                    if s > score:
                        score, best = s, (ccx + x0, ccy + y0, pa,
                                          (x + ex0, y + ey0, ew, eh))
            sig_ok = 1.0
            if best is not None and seed_sig is not None:
                # Is this still made of the same things, in the same proportions, as what was
                # in the box? A cap stays about so many pixels and a torso about so many more.
                # When that stops being true the trace has been handed to something else - the
                # ground, a shadow, the RO - and the right answer is to stay put, not to
                # follow it there.
                x, y, w, h = best[3]
                sig_ok = sig_like(seed_sig, signature(sub[y:y + h, x:x + w], model, keep))
                score *= 0.45 + 0.55 * sig_ok
            if best is not None and score > 0.18 and sig_ok > 0.35:
                nx, ny, _a = best[0], best[1], best[2]
                if dt > 0:
                    vx = 0.6 * vx + 0.4 * (nx - cx) / dt
                    vy = 0.6 * vy + 0.4 * (ny - cy) / dt
                cx, cy, miss = nx, ny, 0
                _bx, _by, bwd, bhd = best[3]           # let the box breathe with the person
                wid = 0.75 * wid + 0.25 * float(max(6, bwd))
                hei = 0.75 * hei + 0.25 * float(max(6, bhd))
            else:
                # Nothing in the perimeter looks like them. They have not vanished, so stay.
                miss += 1
                cx, cy = px, py
                vx *= 0.5
                vy *= 0.5
            if sizes is not None:
                sizes.append(min(1.0, hei / float(H)))     # how tall they are, for the marker
            if debug is not None:
                debug.append((t, cx, cy, wid, hei, score))
            out.append((t, float(np.clip(cx / W, 0, 1)), float(np.clip(cy / H, 0, 1))))
            done[0] += 1
            if progress and done[0] % 10 == 0:
                progress(0.1 + 0.9 * done[0] / total, _tr("Following the shooter"))
        return out

    fwd = run(list(range(k0, len(frames))))
    bwd = run(list(range(k0, -1, -1)))
    pts = sorted({round(p[0], 4): p for p in (bwd[::-1] + fwd)}.values())
    return pts
