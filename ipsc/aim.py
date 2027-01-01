"""What a transition is made of: leaving the target, moving the gun, and being on the next one before the shot.

Head camera only. In such a video two things move at once: the picture turns with the head, and the
gun moves within the picture. The scene is followed from frame to frame, so that the gun's place can
be given on the ground it was filmed against. There it stands still while the shooter aims, whatever
the head does, and the time between two targets shows as a slope between two flats.

  1. The user points the gun out once. What it and the hands look like in this run is learned from
     all the shots together, against everything else in the same pictures.
  2. Between two shots it is followed as one whole path, not frame by frame, so one bad frame
     cannot send it to the other side of the picture.
  3. The path along the way from the first target to the next gives the two moments.

Whatever cannot be measured says why. A guess is worse than nothing here: the parts are a tenth of a
second or two, and someone will train by them.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from . import review
from .i18n import N_, tr as _tr
from .media import grab_strip, iter_frames, probe

WIDTH = 640
LOOK = 0.11                         # the gun is learned from this long before each shot
LONGEST = 3.0                       # longer than this between two shots is not a transition
PATCH = (0.065, 0.081)              # the piece first looked for at the other shots: w, h in picture widths
LEAST = 0.040                       # moved less than this (picture widths) from one shot to the next: same target
ABOVE = 0.09                        # from the hands to what they point at, in picture widths
MOST_HOLES = 4                      # frames in a row the scene may be lost before giving up
NEAR = 0.06                         # this part of the way from a target is still on it, within 1 to 2 % of the picture
SLOW = 0.13                         # slower than this (picture widths a second) has no clear start or end
LOWERED = 0.06                      # the gun taken this far down (picture widths) has left the target

WHY = {"still": N_("The gun hardly moved"), "sight": N_("The gun was out of sight"),
       "scene": N_("The picture was too dark or blurred"), "rest": N_("The gun never came to rest"),
       "drift": N_("The gun drifted slowly, with no clear start or end"),
       "long": N_("Too long between the shots"), "gun": N_("Couldn't find the gun in the picture")}


@dataclass
class Phases:
    """Seconds, from the shot at a to the shot at b. why is set, and the rest 0, when it couldn't be measured."""
    a: float
    b: float
    leave: float = 0.0              # still on the first target after its last shot
    move: float = 0.0               # on the way
    hold: float = 0.0               # on the next target before the shot
    way: float = 0.0                # how far, in picture widths
    why: str = ""
    by_hand: bool = False

    @property
    def ok(self) -> bool:
        return not self.why


# ------------------------------------------------------------------ the scene
def _scene_once(prev: np.ndarray, cur: np.ndarray, mask: np.ndarray, soft: bool) -> Optional[np.ndarray]:
    p = cv2.goodFeaturesToTrack(prev, 260, 0.004 if soft else 0.01, 7, mask=mask)
    if p is None or len(p) < 12:
        return None
    lk = dict(winSize=(31, 31) if soft else (19, 19), maxLevel=4, criteria=(3, 25, 0.01))
    q, s, _ = cv2.calcOpticalFlowPyrLK(prev, cur, p, None, **lk)
    r, s2, _ = cv2.calcOpticalFlowPyrLK(cur, prev, q, None, **lk)
    ok = (s[:, 0] == 1) & (s2[:, 0] == 1) & (np.linalg.norm(p - r, axis=2)[:, 0] < (1.5 if soft else 0.8))
    if ok.sum() < 10:
        return None
    m, inl = cv2.estimateAffinePartial2D(p[ok], q[ok], ransacReprojThreshold=3.0 if soft else 2.0)
    if m is None or inl.sum() < max(9, 0.35 * ok.sum()):
        return None
    if not 0.85 < float(np.hypot(m[0, 0], m[1, 0])) < 1.18:
        return None
    return np.vstack([m, [0, 0, 1]])


_even = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 6))


def _scene_step(prev: np.ndarray, cur: np.ndarray, mask: np.ndarray) -> Optional[np.ndarray]:
    """How the scene moved from one frame to the other, as a 3x3 matrix, or None when it can't be told."""
    m = _scene_once(prev, cur, mask, False)
    if m is None:                                       # dark or blurred: brought up, and looked at more broadly
        m = _scene_once(_even.apply(prev), _even.apply(cur), mask, True)
    return m


# ------------------------------------------------------------------ the gun
CELL = 4                            # pixels to a cell, in a picture SMALL wide
SMALL = 480
SIDE = 15                           # cells across the piece learned: the gun and the hands on it
BINS = 9


def _features(img: np.ndarray) -> np.ndarray:
    """Edges by direction, and colour, for each cell of a picture (h, w, channels). Light and dark cancel out."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    gx, gy = cv2.Sobel(lab[..., 0], cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(lab[..., 0], cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = np.hypot(gx, gy), (np.arctan2(gy, gx) % np.pi) * BINS / np.pi
    h, w = mag.shape[0] // CELL, mag.shape[1] // CELL
    size = (w, h)
    crop = lambda v: v[:h * CELL, :w * CELL]
    lo = np.floor(ang).astype(int) % BINS
    f = ang - np.floor(ang)
    out = np.zeros((h, w, BINS + 2), np.float32)
    for k in range(BINS):
        v = mag * ((lo == k) * (1 - f) + ((lo + 1) % BINS == k) * f)
        out[..., k] = cv2.resize(crop(v.astype(np.float32)), size, interpolation=cv2.INTER_AREA)
    power = cv2.blur((out[..., :BINS] ** 2).sum(2), (5, 5))
    out[..., :BINS] = np.minimum(out[..., :BINS] / np.sqrt(power + 30.0)[..., None], 0.6)
    # colour as such, not how strong it is: skin and black are the same in shade
    L = cv2.resize(crop(lab[..., 0]), size, interpolation=cv2.INTER_AREA) + 25.0
    for k in (1, 2):
        out[..., BINS + k - 1] = np.clip((cv2.resize(crop(lab[..., k]), size, interpolation=cv2.INTER_AREA) - 128.0) / L, -0.5, 0.5)
    return out


def _small(img: np.ndarray) -> np.ndarray:
    return cv2.resize(img, (SMALL, int(round(SMALL * img.shape[0] / img.shape[1]))), interpolation=cv2.INTER_AREA)


def _turned(img: np.ndarray, x: float, y: float, deg: float, size: float) -> np.ndarray:
    m = cv2.getRotationMatrix2D((x, y), deg, size)
    return cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REPLICATE)


class Gun:
    """What the gun and the hands on it look like in this run. Places are parts of the picture's width."""

    def __init__(self, w: np.ndarray, usual: float, other: float, at: Tuple[float, float], seen: float):
        self.w, self.usual, self.other, self.at, self.seen = w, usual, other, at, seen

    def map(self, img: np.ndarray) -> np.ndarray:
        """How sure it is of the gun, for each cell: 1 is as at the shots, 0 as the likeliest other thing."""
        f = np.pad(_features(_small(img)), ((SIDE // 2,) * 2, (SIDE // 2,) * 2, (0, 0)), mode="edge")
        r = sum(cv2.matchTemplate(f[..., k], self.w[..., k], cv2.TM_CCORR) for k in range(f.shape[2]))
        return (r - self.other) / max(1e-6, self.usual - self.other)

    def peaks(self, img: np.ndarray, keep: int = 10) -> List[Tuple[float, float, float]]:
        r = self.map(img)
        rest, out = r.copy(), []
        for _ in range(keep):
            _, m, _, (x, y) = cv2.minMaxLoc(rest)
            if m < -0.6:
                break
            d = [0.0, 0.0]
            for n, (px, py) in enumerate(((1, 0), (0, 1))):
                if 0 < x < r.shape[1] - 1 and 0 < y < r.shape[0] - 1:
                    a, b, c = r[y - py, x - px], r[y, x], r[y + py, x + px]
                    if a - 2 * b + c < -1e-6:
                        d[n] = float(np.clip(0.5 * (a - c) / (a - 2 * b + c), -0.5, 0.5))
            out.append((float(m), (x + 0.5 + d[0]) * CELL / SMALL, (y + 0.5 + d[1]) * CELL / SMALL))
            rest[max(0, y - 3):y + 4, max(0, x - 3):x + 4] = -9
        return out


def _learn(frames: Sequence[np.ndarray], spots: Sequence[Optional[Tuple[float, float]]]) -> Optional[Gun]:
    """What is at the spots, against everything else in the same pictures."""
    r = SIDE // 2
    pos, neg, held = [], [], []
    rng = np.random.default_rng(1)

    def cut(f, cx, cy):
        f = np.pad(f, ((r, r), (r, r), (0, 0)), mode="edge")
        cx, cy = int(np.clip(cx, 0, f.shape[1] - 2 * r - 1)), int(np.clip(cy, 0, f.shape[0] - 2 * r - 1))
        return f[cy:cy + SIDE, cx:cx + SIDE].ravel()

    for img, at in zip(frames, spots):
        if at is None:
            continue
        s = _small(img)
        x, y = at[0] * SMALL, at[1] * SMALL
        for deg, size in ((0, 1.0), (-12, 1.0), (12, 1.0), (0, 0.88), (0, 1.13)):
            f = _features(_turned(s, x, y, deg, size) if deg or size != 1.0 else s)
            v = cut(f, int(x / CELL), int(y / CELL))
            pos.append(v)
            if not deg and size == 1.0:
                held.append(v)
                for _ in range(70):
                    a, b = rng.integers(0, f.shape[1]), rng.integers(0, f.shape[0])
                    if np.hypot(a - x / CELL, b - y / CELL) > 6:
                        neg.append(cut(f, a, b))
                # and close by, so that it settles on the gun and not beside it
                for a, b in ((7, 0), (-7, 0), (0, 7), (0, -7), (5, 5), (-5, 5), (5, -5), (-5, -5)):
                    neg.append(cut(f, x / CELL + a, y / CELL + b))
    if len(held) < 4:
        return None
    P, N = np.array(pos), np.array(neg)
    mu = N.mean(0)
    C = np.cov((N - mu).T) + 0.012 * np.eye(N.shape[1])
    w = np.linalg.solve(C, P.mean(0) - mu).astype(np.float32)
    gun = Gun(w.reshape(SIDE, SIDE, -1), float(np.median(np.array(held) @ w)), 0.0, (0.5, 0.3), 0.0)
    return gun


ROUND = ((0, 0, 1), (0, 0, 1.35), (-.009, 0, 1), (.009, 0, 1), (0, .012, 1), (0, -.012, 1), (0, .012, 1.35), (0, 0, .8))


def find_gun(frames: Sequence[np.ndarray], at: Tuple[float, float], src: int = 0, cancel=None) -> Optional[Gun]:
    """The gun, from a picture just before each shot. at: where the user pointed it out, in picture widths, in
    picture number src.

    A click is never exact, and some spots on a gun are easier to know again than others. If the one clicked won't do, those
    next to it are tried, a little larger and smaller too."""
    for dx, dy, size in ROUND:
        if cancel and cancel():
            return None
        gun = _find_gun(frames, (at[0] + dx, at[1] + dy), src, size)
        if gun is not None:
            return gun
    return None


def _find_gun(frames, at, src: int, size: float = 1.0, spread: float = 0.16) -> Optional[Gun]:
    if len(frames) < 4:
        return None
    x, y = at
    # The first look is one picture. Matched to the others, it gives a spot in each to learn from.
    W = frames[0].shape[1]
    pw, ph = int(PATCH[0] * W * size), int(PATCH[1] * W * size)
    g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    X, Y = int(np.clip(x * W - pw / 2, 0, W - pw)), int(np.clip(y * W - ph / 2, 0, g[0].shape[0] - ph))
    look = g[src][Y:Y + ph, X:X + pw]
    spots: List[Optional[Tuple[float, float]]] = []
    for f in g:
        ax, ay = int(max(0, X - spread * W)), int(max(0, Y - spread * W))
        r = cv2.matchTemplate(f[ay:Y + ph + int(spread * W), ax:X + pw + int(spread * W)], look, cv2.TM_CCOEFF_NORMED)
        _, m, _, (px, py) = cv2.minMaxLoc(r)
        spots.append(((ax + px + pw / 2) / W, (ay + py + ph / 2) / W) if m > 0.55 else None)
    gun = None
    for turn in range(3):
        new = _learn(frames, spots)
        if new is None:
            return gun
        gun = new
        home = np.median([q for q in spots if q], axis=0)
        got, other = [], []
        for f in frames:
            pk = [q for q in gun.peaks(f, 12)]
            near = [q for q in pk if np.hypot(q[1] - home[0], q[2] - home[1]) < spread * 1.3]
            best = near[0] if near else None
            got.append(best)
            other += [q[0] for q in pk if best and np.hypot(q[1] - best[1], q[2] - best[2]) > 0.05][:1]
        m = np.array([q[0] if q else 0.0 for q in got])
        spots = [(q[1], q[2]) if q and q[0] > 0.45 else None for q in got]
        if sum(q is not None for q in spots) < max(4, 0.4 * len(frames)):
            return None
    raw = gun.usual * m                                 # as it stood with other = 0
    gun.other = float(np.quantile(other, 0.8)) * gun.usual if other else 0.0
    gun.usual = float(np.median(raw[m > 0.45]))
    gun.at = tuple(float(v) for v in np.median([q for q in spots if q], axis=0))
    gun.seen = float(np.mean([q is not None for q in spots]))
    return gun if gun.usual > 1.25 * gun.other else None


SURE = 0.35                         # from here a frame shows the gun (1 = as at the shots, 0 = the likeliest other thing)


def _path(cands: List[List[Tuple[float, float, float]]], fps: float) -> List[Optional[Tuple[float, float, float]]]:
    """The one path through the frames that looks like the gun all along and never jumps."""
    MISS = 0.80                                         # what a frame without the gun costs
    free = 0.03 + 1.6 / fps                             # this far in a frame is a fast swing
    cost, back = [], []
    for i, cs in enumerate(cands):
        states = [float(np.clip(1.0 - m, 0.0, 1.6)) for m, _, _ in cs] + [MISS]
        if i == 0:
            cost.append(states)
            back.append([0] * len(states))
            continue
        pc, ps = cost[-1], cands[i - 1]
        c, b = [], []
        for j, s in enumerate(states):
            best, arg = 1e9, 0
            for q, old in enumerate(pc):
                if j < len(cs) and q < len(ps):
                    d = float(np.hypot(cs[j][1] - ps[q][1], cs[j][2] - ps[q][2]))
                    step = 2.0 * d + (25.0 * (d - free) if d > free else 0.0)
                else:
                    step = 0.0 if j == len(cs) and q == len(ps) else 0.35
                if old + step < best:
                    best, arg = old + step, q
            c.append(best + s)
            b.append(arg)
        cost.append(c)
        back.append(b)
    out, j = [None] * len(cands), int(np.argmin(cost[-1]))
    for i in range(len(cands) - 1, -1, -1):
        out[i] = cands[i][j] if j < len(cands[i]) and cands[i][j][0] >= SURE else None
        j = back[i][j]
    return out


# ------------------------------------------------------------------ the two moments
def split_up(t: np.ndarray, x: np.ndarray, y: np.ndarray, a: float, b: float, fps: float,
             low: Optional[np.ndarray] = None) -> Phases:
    """The parts of the time from a to b, from where the gun was on the scene (picture widths)."""
    out = Phases(a, b)
    ok = ~np.isnan(x)
    near_a = ok & (t >= a - 0.09) & (t <= a + 0.05)
    near_b = ok & (t >= b - 0.13) & (t <= b - 0.4 / fps)
    if near_a.sum() < 2 or near_b.sum() < 2:
        out.why = "sight"
        return out
    A = np.array([np.median(x[near_a]), np.median(y[near_a])])
    B = np.array([np.median(x[near_b]), np.median(y[near_b])])
    way = float(np.hypot(*(B - A)))
    out.way = round(way, 4)
    if way < LEAST:
        out.why = "still"
        return out
    inside = (t >= a - 0.5 / fps) & (t <= b + 0.5 / fps)
    gone, away = inside & ~ok, None
    # A frame or two can be bridged. More than that, and the moment may be in the hole.
    run = longest = 0
    for g in gone[inside]:
        run = run + 1 if g else 0
        longest = max(longest, run)
    if longest > max(2, 0.07 * fps):
        # Out through the bottom of the picture and back in the same way: lowered, and it was on its way all along.
        gap = np.where(gone)[0]
        before_, after_ = np.where(ok & (t < t[gap[0]]))[0], np.where(ok & (t > t[gap[-1]]))[0]
        if low is None or not len(before_) or not len(after_) or min(low[before_[-1]], low[after_[0]]) < 0.74:
            out.why = "sight"
            return out
        away = (float(t[gap[0]]), float(t[gap[-1]]))
    X, Y = np.interp(t, t[ok], x[ok]), np.interp(t, t[ok], y[ok])
    u = (B - A) / way
    along = (X - A[0]) * u[0] + (Y - A[1]) * u[1]
    across = np.abs((X - A[0]) * u[1] - (Y - A[1]) * u[0])
    near = float(np.clip(NEAR * way, 0.010, 0.020))
    # Off the first target: on the way to the next. Recoil goes across the way and doesn't count, but a gun
    # that is lowered does.
    off_a = np.maximum(along, across - LOWERED + near)
    # On the next: near it in every direction, so a gun still on its way up isn't there yet.
    off_b = np.hypot(X - B[0], Y - B[1])
    k = np.where((t >= a) & (t <= b))[0]
    if len(k) < 4:
        out.why = "still"
        return out
    half = [i for i in k if off_a[i] >= 0.5 * way or across[i] > LOWERED]
    if not half:
        out.why = "rest"
        return out

    def cross(v, i):
        """When v passed near between frame i - 1 and i."""
        if i <= 0 or v[i] == v[i - 1]:
            return t[i]
        return t[i - 1] + float(np.clip((near - v[i - 1]) / (v[i] - v[i - 1]), 0, 1)) * (t[i] - t[i - 1])

    i = half[0]                                         # clearly on the way: back to where it left
    while i > k[0] and off_a[i - 1] > near:
        i -= 1
    t0 = cross(off_a, i)
    # It may swing too far and come back. On target is from where it stays.
    j = k[-1]
    while j > half[0] and off_b[j - 1] <= near:
        j -= 1
    t1 = cross(off_b, j)
    t0, t1 = float(np.clip(t0, a, b)), float(np.clip(t1, a, b))
    if t1 <= t0 or t1 >= b - 0.5 / fps and off_b[k[-1]] > near:
        out.why = "rest"
        return out
    if away and (t0 > away[0] or t1 < away[1]):
        out.why = "sight"                               # one of the moments is where it couldn't be seen
        return out
    if way / (t1 - t0) < SLOW:
        out.why = "drift"
        return out
    out.leave, out.move, out.hold = round(t0 - a, 3), round(t1 - t0, 3), round(b - t1, 3)
    return out


# ------------------------------------------------------------------ all of it
def lag(sets: Sequence[Tuple[float, np.ndarray, List[np.ndarray]]], gun: Gun, fps: float) -> float:
    """How much later the bang is heard than the shot is seen. A camera can be a frame or two out.

    sets: for each shot its time, and the frames around it. The gun jumps, and there may be fire, in the
    frame it goes off.
    """
    offs = []
    for s, t, fr in sets:
        if len(fr) < 6:
            continue
        v = np.array([pk[0][0] if pk else 0.0 for pk in (gun.peaks(f, 1) for f in fr)])
        # It is itself, and then for a frame or two it isn't.
        k = next((i for i in range(2, len(v)) if v[i] < np.median(v[:i]) - 0.28 and v[:i].min() > SURE), None)
        if k is not None:
            offs.append(s - (t[k] - 0.5 / fps))
    if len(offs) < 4:
        return 0.0
    mid = float(np.median(offs))
    if np.median(np.abs(np.array(offs) - mid)) > max(0.025, 0.8 / fps):
        return 0.0                                      # they don't agree: nothing to go by
    return float(np.clip(mid, -0.10, 0.10))


@dataclass
class Met:
    """The gun in a run, learned once and used for everything."""
    gun: Optional[Gun]
    lag: float = 0.0                # the bang is heard this much after the shot is seen
    fps: float = 30.0


class Film:
    """The run read once, from the beep to the last shot, and looked at many times. Opening a video for each shot takes
    longer than everything else together."""

    MOST = 2600                     # frames. Longer runs are read bit by bit as before, to go easy on the memory
    now: Optional["Film"] = None

    def __init__(self, path, lo, hi, fps, say=None, stop=None):
        self.path, self.lo, self.hi, self.t, self.jpg = path, lo, hi, [], []
        for t, g in iter_frames(path, lo, hi, width=1280, src_fps=fps):
            if stop and stop():
                break
            self.t.append(t)
            self.jpg.append(cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, 93])[1])
            if say:
                say(min(1.0, (t - lo) / max(0.1, hi - lo)), _tr("Reading the run"))

    @classmethod
    def load(cls, path, lo, hi, fps, say=None, stop=None):
        cls.now = None
        if (hi - lo) * fps <= cls.MOST:
            f = cls(path, lo, hi, fps, say, stop)
            cls.now = f if f.t else None

    def get(self, a, b, width):
        for t, j in zip(self.t, self.jpg):
            if a - 1e-4 <= t <= b + 1e-4:
                g = cv2.imdecode(j, cv2.IMREAD_COLOR)
                yield t, g if width == g.shape[1] else cv2.resize(g, (width, int(round(width * g.shape[0] / g.shape[1] / 2)) * 2),
                                                                  interpolation=cv2.INTER_AREA)


def frames(path, a, b, width, fps):
    """(time, picture) from a to b, from the run as read if it is there."""
    f = Film.now
    if f is not None and f.path == path and f.lo <= a + 1e-3 and b <= f.hi + 1e-3:
        yield from f.get(a, b, width)
    else:
        for t, g in iter_frames(path, a, b, width=width, src_fps=fps):
            yield t, g.copy()


def _read(path, a, b, fps, lo, hi):
    """Frames from a to b, and never from before the beep or after the last shot."""
    got = list(frames(path, max(lo, a), min(hi, b), WIDTH, fps))
    return np.array([t for t, _ in got]), [g for _, g in got]


def meet(path: str, shots: Sequence[float], at: Sequence[float], beep: float = 0.0, progress=None, cancel=None) -> Met:
    """Learn the gun. at: where it is just before one of the shots, as (the shot's time, x, y) in picture widths."""
    say, stop = progress or (lambda v, m="": None), cancel or (lambda: False)
    fps = float(min(probe(path).fps or 30.0, 120.0))
    sets = []
    for n, s in enumerate(shots):
        if stop():
            return Met(None, 0.0, fps)
        say(n / len(shots), _tr("Looking for the gun"))
        t, f = _read(path, s - 0.17, s + 0.09, fps, beep, shots[-1] + 0.5 / fps)
        if f:
            sets.append((s, t, f))
    before = [f[int(np.argmin(np.abs(t - (s - LOOK))))] for s, t, f in sets]
    gun = find_gun(before, (at[1], at[2]), min(range(len(sets)), key=lambda k: abs(sets[k][0] - at[0])), stop) if sets else None
    return Met(gun, lag(sets, gun, fps) if gun else 0.0, fps)


def measure(path: str, shots: Sequence[float], pairs: Sequence[Tuple[int, int]], at: Sequence[float],
            progress: Optional[Callable[[float, str], None]] = None, cancel: Optional[Callable[[], bool]] = None,
            avoid: Sequence[Tuple[float, float, float, float]] = (), detail: Optional[dict] = None, met: Optional[Met] = None,
            beep: float = 0.0) -> List[Phases]:
    """The parts of the time between each pair of shots (indexes into shots, seconds into the video).

    avoid: parts of the picture to keep out of it, such as something already drawn on the video.
    at: where the gun is just before one of the shots, as (the shot's time, x, y) in picture widths.
    """
    say = progress or (lambda v, m="": None)
    stop = cancel or (lambda: False)
    shots, pairs = list(shots), list(pairs)
    if not pairs:
        return []
    if met is None:
        met = meet(path, shots, at, beep, lambda v, m="": say(0.30 * v, m), stop)
    if stop():
        return []
    gun, off, fps = met.gun, met.lag, met.fps
    if gun is None:
        return [Phases(shots[i], shots[j], why="gun") for i, j in pairs]
    if detail is not None:
        detail.update(gun=gun, lag=off, fps=fps, paths={})
    out: List[Phases] = []
    for n, (i, j) in enumerate(pairs):
        if stop():
            return []
        say(0.35 + 0.65 * n / len(pairs), _tr("Following the gun between the shots"))
        a, b = shots[i] - off, shots[j] - off
        if b - a > LONGEST:
            out.append(Phases(shots[i], shots[j], why="long"))
            continue
        t, fr = _read(path, a - 0.14, b + 0.08, fps, beep, shots[-1] + 0.5 / fps)
        ph = _one(t, fr, a, b, fps, gun, avoid, detail, (i, j)) if len(fr) > 6 else Phases(a, b, why="scene")
        ph.a, ph.b = shots[i], shots[j]
        out.append(ph)
    say(1.0, "")
    return out


def _one(t, frames, a, b, fps, gun: Gun, avoid, detail, key) -> Phases:
    H, W = frames[0].shape[:2]
    with ThreadPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) - 1))) as pool:
        path_ = _path(list(pool.map(gun.peaks, frames)), fps)
    grey = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    base = np.full((H, W), 255, np.uint8)
    base[int(0.94 * H):] = 0
    for x0, y0, x1, y1 in avoid:
        base[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = 0
    # Where each point of the scene was in the first frame. A frame too blurred to follow is left
    # out, and the next is held against the last good one.
    M, xs, ys = np.eye(3), [], []
    good, holes, unseen = 0, 0, []
    for q in range(len(frames)):
        known = True
        if q:
            mask = base.copy()
            pt = path_[good] or path_[q]
            cx, cy = (pt[1] * W, pt[2] * W) if pt else (gun.at[0] * W, gun.at[1] * W)
            # the gun, the hands under it and the arms below them are not the scene
            cv2.fillPoly(mask, [np.array([[cx - 0.06 * W, cy - 0.08 * W], [cx + 0.06 * W, cy - 0.08 * W],
                                          [cx + 0.30 * W, H], [cx - 0.30 * W, H]], np.int32)], 0)
            step = _scene_step(grey[good], grey[q], mask) if holes < MOST_HOLES else None
            if step is None:
                known = False
                holes += 1
            else:
                M = M @ np.linalg.inv(step)
                good, holes = q, 0
        unseen.append(not known)
        pt = path_[q]
        if not known or pt is None:
            xs.append(np.nan)
            ys.append(np.nan)
        else:
            # where it points, a little above where it is held: the ground under the hands is far closer than the target
            g = M @ np.array([pt[1] * W, (pt[2] - ABOVE) * W, 1.0])
            xs.append(g[0] / W)
            ys.append(g[1] / W)
    x, y = np.array(xs), np.array(ys)
    low = np.array([p[2] * W / H if p else np.nan for p in path_])
    if detail is not None:
        detail["paths"][key] = (t, x, y, path_, low, holes >= MOST_HOLES)
    if holes >= MOST_HOLES:
        return Phases(a, b, why="scene")
    ph = split_up(t, x, y, a, b, fps, low)
    if ph.why == "sight" and sum(unseen) > sum(p is None for p in path_):
        ph.why = "scene"
    return ph


# ------------------------------------------------------------------ in the project
SAME = 0.08                         # a shot moved less than this is still the same shot


def picture(path: str, shot: float) -> Optional[np.ndarray]:
    """The picture in which the gun is pointed out."""
    fr = grab_strip(path, max(0.0, shot - LOOK), float(probe(path).fps or 30.0), 0, 0, (0.0, 0.0, 1.0, 1.0), 1280)
    return fr[0][1] if fr else None


def wanted(track) -> List[Tuple[int, int]]:
    """The transitions: pairs of shots."""
    return [(i - 1, i) for i, k in enumerate(review.sorts(track)) if k == "transition"] if track.beep_time is not None else []


def keep(track, found: Sequence[Phases]) -> None:
    """Put what was measured in the project. What was put right by hand stays."""
    hand = [q for q in track.aim if q[6]]
    new = []
    for p in found:
        if any(abs(q[0] - p.a) < SAME and abs(q[1] - p.b) < SAME for q in hand):
            continue
        new.append([p.a, p.b, p.a + p.leave if p.ok else 0.0, p.b - p.hold if p.ok else 0.0, p.way, p.why, 0])
    track.aim = sorted(hand + new)


def by_hand(track, i: int, left: float, arrived: float) -> None:
    """The moments before shot i, seconds into the video, as the user sees them."""
    shots = track.sorted_shots()
    a, b = shots[i - 1], shots[i]
    left = min(max(left, a), b)
    arrived = min(max(arrived, left), b)
    old = next((q for q in track.aim if abs(q[0] - a) < SAME and abs(q[1] - b) < SAME), None)
    track.aim = sorted([q for q in track.aim if q is not old] + [[a, b, left, arrived, old[4] if old else 0.0, "", 1]])


def of(track) -> Dict[int, Phases]:
    """What is known of the time before each shot. The moments stay where they are in the film if a shot is moved."""
    shots, kinds, out = track.sorted_shots(), review.sorts(track) if track.beep_time is not None else [], {}
    for a, b, left, arrived, way, why, hand in track.aim:
        i = next((k for k in range(1, len(shots)) if abs(shots[k - 1] - a) < SAME and abs(shots[k] - b) < SAME), None)
        if i is None or kinds[i] != "transition":
            continue
        p = Phases(shots[i - 1], shots[i], way=way, why=why if why in WHY else "", by_hand=bool(hand))
        if p.ok:
            left = min(max(left, p.a), p.b)
            arrived = min(max(arrived, left), p.b)
            p.leave, p.move, p.hold = left - p.a, arrived - left, p.b - arrived
        out[i] = p
    return out


PARTS = {"leave": N_("Leaving the target"), "move": N_("Moving the gun"), "hold": N_("Gun still before the shot")}
ENOUGH = 4                          # fewer measured than this say nothing about someone's usual


def usual(parts: Sequence[Phases]) -> Dict[str, float]:
    parts = [p for p in parts if p.ok]
    return {k: float(np.median([getattr(p, k) for p in parts])) for k in PARTS} if parts else {}


def expected(parts: Sequence[Phases]) -> Callable[[Phases, str], float]:
    """What a part usually takes this shooter. A longer way takes longer, about as the square root of it."""
    parts = [p for p in parts if p.ok]
    mid = usual(parts)
    pace = [p.move / p.way ** 0.5 for p in parts if p.way > 0]
    pace = float(np.median(pace)) if pace else 0.0
    return lambda p, k: pace * p.way ** 0.5 if k == "move" and pace and p.way > 0 else mid[k]


def to_win(parts: Sequence[Phases]) -> Dict[str, float]:
    """The seconds each part would give if the slow ones had been like the usual ones."""
    parts = [p for p in parts if p.ok]
    if len(parts) < ENOUGH:
        return {}
    want = expected(parts)
    return {k: float(sum(max(0.0, getattr(p, k) - want(p, k)) for p in parts)) for k in PARTS}
