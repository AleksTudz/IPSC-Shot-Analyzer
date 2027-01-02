"""Which target each shot was aimed at, and how long the aim was on it.

Head camera only, and with the gun already pointed out (aim.py). The sights can't be seen from the head, but the
gun sits the same way under the line of sight every time. So where targets usually are, seen from the gun, when a
shot goes off says where the gun points. That is good enough to tell one target from the next and when the aim came
onto it. It is not good enough to tell an alpha from a charlie.

The shots marked in the main window decide everything. Nothing is looked for without one, and nothing before the
beep or after the last shot.

Steel is found by its falling (steel.py), and by looking like steel that fell or that the user has pointed out.

Where the gun sits under the line of sight is much the same from one run to the next, as long as the camera sits the
same way. It is remembered for each shooter, and is where the next run starts from. Each run still settles on its own.

A target that was chosen wrongly is put right with a click. That moves the other shots in the run, since the place
where the gun points is worked out again, and it is remembered: what was a target and what wasn't helps the choice
in later videos too.
"""
from __future__ import annotations

import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from . import aim, applog, review, steel
from .folders import data_dir
from .i18n import N_, tr as _tr
from .media import probe

WIDE = 1280                         # targets are small: looked for in a larger picture than the gun
SMALLEST = 0.0125                   # half a target's width or height, in picture widths. Smaller is netting and leaves
REACH = 0.15                        # this far round where the gun points
OFF = 0.055                         # a target farther from there than this is not the one aimed at
EDGE = 1.15                         # the aim is on the target this far out, in half targets
LOOK_BACK = 2.0                     # seconds before a shot
LOST = 0.11                         # the target may be out of sight this long and still count as followed
KEEP = 6                            # candidates kept for each shot
SMALL_TARGET = 0.05                 # narrower than this part of the picture is a small target

WHY = {"gun": N_("The gun was out of sight"), "none": N_("No target found where the gun points"),
       "said": N_("You said there was no target here"), "off": N_("The aim seemed to be beside the target"),
       "lost": N_("The target couldn't be seen all the way back")}


# ------------------------------------------------------------------ shapes that could be targets
def _parts(regions):
    """Each patch, and when it looks like targets that touch, the targets one by one."""
    for r in regions:
        yield r
        a = len(r)
        if not 220 <= a <= 25000:
            continue
        x0, y0 = r.min(0)
        w, h = r.max(0) - [x0, y0] + 1
        solid = a / max(cv2.contourArea(cv2.convexHull(r)), 1)
        if not 0.62 < solid < 0.965 or max(w, h) / min(w, h) > 3.2:
            continue
        m = np.zeros((h + 4, w + 4), np.uint8)
        m[r[:, 1] - y0 + 2, r[:, 0] - x0 + 2] = 1
        d = cv2.distanceTransform(cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), cv2.DIST_L2, 5)
        tops, rest = [], d.copy()
        for _ in range(3):
            _, v, _, (px, py) = cv2.minMaxLoc(rest)
            if v < 4.5 or tops and v < 0.72 * tops[0][0]:
                break
            tops.append((v, px, py))
            cv2.circle(rest, (px, py), int(1.25 * v), 0, -1)
        if len(tops) < 2:
            continue
        yy, xx = np.nonzero(m)
        mine = np.stack([np.hypot(xx - px, yy - py) - v for v, px, py in tops]).argmin(0)
        for k in range(len(tops)):
            p = np.c_[xx[mine == k] - 2 + x0, yy[mine == k] - 2 + y0].astype(np.int32)
            if len(p) > 90:
                yield p


def shapes(img: np.ndarray, near: Optional[Tuple[float, float]] = None, reach: float = REACH) -> List[List[float]]:
    """Even patches that are octagons or round, seen from any side: [x, y, half width, half height, *what it is like].

    Places and sizes are parts of the picture's width. near: only round here."""
    s = WIDE / img.shape[1]
    full_h = int(round(img.shape[0] * s))
    ox = oy = 0
    if near is not None:
        # cut first, scaled after: it is the scaling and the looking that take time
        x0, x1 = (int(np.clip((near[0] + q * reach) * img.shape[1], 0, img.shape[1])) for q in (-1, 1))
        y0, y1 = (int(np.clip((near[1] + q * reach) * img.shape[1], 0, img.shape[0])) for q in (-1, 1))
        if x1 - x0 < 24 or y1 - y0 < 24:
            return []
        img = img[y0:y1, x0:x1]
        ox, oy = x0 * s, y0 * s
    im = img if abs(s - 1) < 1e-3 else cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    H, W = im.shape[:2]
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)
    light = lab[..., 0].astype(np.float32)
    warm = np.clip(128 + (lab[..., 2].astype(np.float32) - 128) * 110 / (light + 25), 0, 255).astype(np.uint8)
    found = []
    for c in (lab[..., 0], warm):
        regions, boxes = cv2.MSER_create(4, 70, 30000, 0.35, 0.1).detectRegions(cv2.GaussianBlur(c, (3, 3), 0))
        # most of them are leaves, netting and whole walls: gone before anything is worked out
        regions = [r for r, b in zip(regions, boxes) if min(b[2], b[3]) >= 2 * SMALLEST * WIDE and len(r) >= 0.35 * b[2] * b[3]]
        for r in _parts(regions):
            a = len(r)
            x0, y0 = r.min(0)
            x1, y1 = r.max(0)
            w, h = x1 - x0 + 1, y1 - y0 + 1
            if min(w, h) / 2 < SMALLEST * WIDE or not 0.35 < w / h < 2.2 or not 0.6 <= a / (w * h) <= 0.93:
                continue
            if x0 <= 1 or y0 <= 1 or x1 >= W - 2 or y1 >= H - 2:
                continue
            hull = cv2.convexHull(r)
            if a / max(cv2.contourArea(hull), 1) < 0.88:
                continue
            m = np.zeros((h + 12, w + 12), np.uint8)
            cv2.fillConvexPoly(m, (hull - [x0 - 6, y0 - 6]).astype(np.int32), 255)
            yy, xx = np.nonzero(m)
            p = np.c_[xx, yy].astype(float)
            mid = p.mean(0)
            e, v = np.linalg.eigh(np.cov((p - mid).T))
            if e[0] <= 0 or np.sqrt(e[1] / e[0]) > 2.0:
                continue
            # squeezed until it is as wide as it is high: then an octagon or a plate is about as far out all the way round
            q = (hull[:, 0] - [x0 - 6, y0 - 6] - mid) @ (v @ np.diag(e ** -0.5) @ v.T).T
            q = q[np.argsort(np.arctan2(q[:, 1], q[:, 0]))]
            q = np.vstack([q, q[:1]])
            t = np.linspace(0, 1, 12)[:, None]
            out = np.hypot(*np.vstack([q[i] * (1 - t) + q[i + 1] * t for i in range(len(q) - 1)]).T)
            even = out.min() / out.max()
            if even < (0.80 if a > 250 else 0.74):
                continue
            ya, xa = max(0, y0 - 6), max(0, x0 - 6)
            sub = lab[ya:y1 + 7, xa:x1 + 7].astype(np.float32)
            m = m[ya - y0 + 6:, xa - x0 + 6:][:sub.shape[0], :sub.shape[1]]
            inn = cv2.erode(m, np.ones((3, 3))) > 0
            ring = (cv2.dilate(m, np.ones((9, 9))) > 0) & ~(cv2.dilate(m, np.ones((3, 3))) > 0)
            if inn.sum() < 25 or ring.sum() < 25:
                continue
            a_, b_ = sub[inn].mean(0), sub[ring].mean(0)
            far, rough = float(np.linalg.norm(a_ - b_)), float(np.linalg.norm(sub[inn].std(0)))
            if far < 14 or rough > 0.55 * far:
                continue
            like = [np.log(w / WIDE / 0.05), np.log(w / h) * 2, (even - 0.88) * 10, far / 60, rough / far * 3, (a_[0] - 110) / 60,
                    (a_[1] - 128) / 12, (a_[2] - 128) / 15, (a_[0] - b_[0]) / 50]
            found.append((far / (rough + 4) * even, [((x0 + x1) / 2 + ox) / WIDE, ((y0 + y1) / 2 + oy) / WIDE, w / 2 / WIDE, h / 2 / WIDE,
                                                     *(round(float(z), 3) for z in like)]))
    found.sort(key=lambda f: -f[0])
    out = []
    for _, f in found:
        if f[1] < full_h / WIDE and all(np.hypot(f[0] - o[0], f[1] - o[1]) > 0.6 * max(f[3], o[3]) for o in out):
            out.append([round(float(z), 4) for z in f])
    return out


# ------------------------------------------------------------------ what corrections have taught
class Taste:
    """What was a target and what wasn't, by the user's corrections, kept for the next video."""

    MOST = 1500

    def __init__(self, path=None):
        self.path = path or data_dir() / "targets.json"
        self.rows: Dict[str, List[list]] = {}           # a run: [[1 or 0, *what it is like], ...]
        self.dropped: Dict[str, List[list]] = {}        # forgotten on purpose: not to be learned again from the same project
        self.looks: Dict[str, List[list]] = {}          # a run: [[kind, *its colour against what is round it, its own], ...]
        self.places: Dict[str, Dict[str, list]] = {}    # who and which camera: {a run: [x, y from the gun to the target, and what the gun looks like]}
        self.w: Optional[np.ndarray] = None
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows = {str(k): [[float(z) for z in r] for r in v if len(r) == 10] for k, v in d.get("runs", {}).items()}
            self.dropped = {str(k): v for k, v in d.get("dropped", {}).items()}
            self.looks = {str(k): [[str(r[0]), *map(float, r[1:])] for r in v if len(r) == 6] for k, v in d.get("looks", {}).items()}
            self.places = {str(k): {str(n): q for n, q in v.items() if len(q) == 5} for k, v in d.get("places", {}).items()}
        except FileNotFoundError:
            pass
        except Exception:  # noqa: BLE001 - a damaged file: start over rather than not at all
            applog.exception("the targets learned couldn't be read")
        self._fit()

    @property
    def n(self) -> int:
        return sum(len(v) for v in self.rows.values())

    def put(self, run: str, rows: List[list]) -> bool:
        """What the corrections in this run say. Replaces what it said before, so a correction taken back is gone."""
        gone = self.dropped.get(run, [])
        rows = [r for r in rows if r not in gone]
        if rows == self.rows.get(run, []):
            return False
        self.rows.pop(run, None)
        if rows:
            self.rows[run] = rows
        while self.n > self.MOST and len(self.rows) > 1:
            self.rows.pop(next(iter(self.rows)))
        self._fit()
        self._save()
        return True

    def put_looks(self, run: str, rows: List[list]):
        """The kinds of target the user has pointed out in this run, and what they looked like."""
        rows = [r for r in rows if r not in self.dropped.get(run, [])]
        if rows != self.looks.get(run, []):
            self.looks.pop(run, None)
            if rows:
                self.looks[run] = rows
            while len(self.looks) > 200:
                self.looks.pop(next(iter(self.looks)))
            self._save()

    def put_place(self, who: str, run: str, off: Sequence[float]):
        d = self.places.setdefault(who, {})
        if d.get(run, [])[:2] != list(off)[:2]:
            d.pop(run, None)
            d[run] = list(off)
            while len(d) > 12:                          # the latest say most about how the camera sits now
                d.pop(next(iter(d)))
            self._save()

    def forget(self):
        for k, v in self.looks.items():
            self.dropped[k] = self.dropped.get(k, []) + v
        self.looks, self.places = {}, {}
        for k, v in self.rows.items():
            self.dropped[k] = self.dropped.get(k, []) + v
        self.rows = {}
        self._fit()
        self._save()

    def _save(self):
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"runs": self.rows, "dropped": self.dropped, "looks": self.looks, "places": self.places}), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            applog.exception("the targets learned couldn't be saved")

    def _fit(self):
        """A weight for each thing measured. Held back, so that a handful of corrections only nudges it."""
        rows = [r for v in self.rows.values() for r in v]
        self.w = None
        if not rows:
            return
        d = np.array(rows, float)
        y, x = d[:, 0], np.c_[np.ones(len(d)), np.clip(d[:, 1:], -4, 4)]
        w = np.zeros(x.shape[1])
        hold = np.full(x.shape[1], 1.0)
        for _ in range(25):
            p = 1 / (1 + np.exp(-np.clip(x @ w, -30, 30)))
            step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + np.diag(hold), x.T @ (y - p) - hold * w)
            w = w + step
            if np.abs(step).max() < 1e-6:
                break
        self.w = w

    def __call__(self, c: Sequence[float]) -> float:
        """How much more likely than not a target, as learned: 0 when nothing is known.

        A few corrections only tip the scales between two that are about as likely. It takes a dozen or more before
        something is turned down by its looks: what was ringed wrongly may be a real target next to the right one."""
        if self.w is None or len(c) < 13:
            return 0.0
        most = 3.0 * self.n / (self.n + 14)
        return float(np.clip(self.w[0] + np.clip(np.array(c[4:13]), -4, 4) @ self.w[1:], -most, most))


_taste: Optional[Taste] = None


def taste() -> Taste:
    global _taste
    if _taste is None:
        _taste = Taste()
    return _taste


# ------------------------------------------------------------------ choosing
# A row in Track.aimed: {"t": the shot, "g": [x, y] of the gun or [], "c": candidates, "pick": which one or -1,
# "hand": 1 when the user said so, "was": what the app had chosen instead, "since": when the aim came on or None,
# "from": how far back was looked, "p": the time of the picture the places are from}
def _offset(rows: Sequence[dict], usual: Optional[Sequence[float]] = None) -> Optional[Tuple[float, float]]:
    """Where targets are from the gun when shots go: the place that most shots agree on. What the user has said counts
    for more, and alone if nothing else agrees. Steel that fell there counts for more too. usual: where it was in the runs
    before. It breaks a tie, and is what there is to go by when this run is too short to say."""
    usual = tuple(usual) if usual else None
    said = [(c[0] - r["g"][0], c[1] - r["g"][1]) for r in rows if r["g"] and r["hand"] and r["pick"] >= 0 for c in [r["c"][r["pick"]]]]
    free = [(n, c[0] - r["g"][0], c[1] - r["g"][1], taste()(c)) for n, r in enumerate(rows) if r["g"] and not r["hand"] for c in r["c"]]
    free = [f for f in free if f[3] > -1.5]
    # a shot that felled steel says where it was aimed, whatever else was near
    fell = {n: [(f[0] - r["g"][0], f[2] - r["g"][1]) for f in r.get("fell", ()) if f[1] > 3.0] for n, r in enumerate(rows) if r["g"] and not r["hand"]}
    free += [(n, x, y, 0.0) for n, v in fell.items() for x, y in v]
    if not said and len({f[0] for f in free}) < 3:
        return usual
    near = 0.035

    def votes(x, y):
        return 3 * sum(np.hypot(a - x, b - y) < near for a, b in said) + len({f[0] for f in free if np.hypot(f[1] - x, f[2] - y) < near}) + (
            1.5 if usual and np.hypot(usual[0] - x, usual[1] - y) < near else 0)
    places = said + [f[1:3] for f in free]
    # the target is above the gun, not below it or far out to the side: those are feet, floors and walls
    places = [q for q in places if q in said or (-0.25 < q[1] < 0.02 and abs(q[0]) < 0.14)]
    if not places:
        return usual
    x, y = max(places, key=lambda q: (votes(*q), -abs(q[0])))
    if not said and votes(x, y) < 3:
        return usual
    mine = [(a, b) for a, b in said if np.hypot(a - x, b - y) < 2 * near] * 3
    for n in {f[0] for f in free}:
        c = min((f for f in free if f[0] == n), key=lambda f: np.hypot(f[1] - x, f[2] - y))
        if np.hypot(c[1] - x, c[2] - y) < near:
            mine.append(c[1:3])
    return tuple(round(float(v), 4) for v in np.median(mine, axis=0)) if mine else (x, y)


def _choose(rows: Sequence[dict], off) -> List[int]:
    """Which target each shot was aimed at. Says which rows were changed; what the user said is left alone."""
    changed = []
    for n, r in enumerate(rows):
        if r["hand"] or r.get("steel") and off and r["pick"] >= 0 and np.hypot(
                r["c"][r["pick"]][0] - r["g"][0] - off[0], r["c"][r["pick"]][1] - r["g"][1] - off[1]) < OFF:
            continue                                    # steel has been gone through with more than its place to go by
        pick = -1
        if off and r["g"]:
            x, y = r["g"][0] + off[0], r["g"][1] + off[1]
            best = 9.0
            for k, c in enumerate(r["c"]):
                d = float(np.hypot(c[0] - x, c[1] - y))
                t = taste()(c)
                if len(c) >= 13 and d < max(OFF, 1.3 * c[2]) and t > -2.0 and d / OFF - 0.35 * t < best:
                    best, pick = d / OFF - 0.35 * t, k
        if pick != r["pick"]:
            r["pick"] = pick
            r["since"] = None
            changed.append(n)
        if pick >= 0:
            r["kind"] = "paper"
        else:
            r.pop("kind", None)
    return changed


# ------------------------------------------------------------------ measuring
_met: Dict[tuple, aim.Met] = {}


def _key(path, shots, at):
    return path, tuple(round(s, 2) for s in shots), tuple(at)


def _meeting(path, shots, at, beep, say, stop) -> Optional[aim.Met]:
    """The gun in this run. Kept for the next correction, since it takes a few seconds to learn."""
    key = _key(path, shots, at)
    if key not in _met:
        m = aim.meet(path, shots, at, beep, say, stop)
        if stop():
            return None
        _met.clear()
        _met[key] = m
    return _met[key]


def measure(path: str, shots: Sequence[float], beep: float, pairs: Sequence[Tuple[int, int]], at: Sequence[float], old: Sequence[dict] = (),
            progress: Optional[Callable[[float, str], None]] = None, cancel: Optional[Callable[[], bool]] = None, usual=None, metal: bool = True):
    """Everything from one click on the gun: (the transitions, the rows for the targets, where the gun points) or None.

    usual: what is remembered of that from the runs before. metal: look for steel too, which takes about as long again."""
    say, stop = progress or (lambda v, m="": None), cancel or (lambda: False)
    shots = list(shots)
    fps = float(min(probe(path).fps or 30.0, 120.0))
    try:
        # steel hit by the last shot needs a moment to fall
        aim.Film.load(path, beep, shots[-1] + (0.7 if metal else 0.5 / fps), fps, lambda v, t="": say(0.15 * v, t), stop)
        return None if stop() else _measure(path, shots, beep, pairs, at, old, say, stop, usual, metal)
    finally:
        aim.Film.now = None


def _measure(path, shots, beep, pairs, at, old, say, stop, usual=None, metal=True):
    m = _meeting(path, shots, at, beep, lambda v, t="": say(0.15 + 0.10 * v, t), stop)
    if stop():
        return None
    if m.gun is not None:
        usual = _carried(m, path, shots, beep, usual) if usual else None
    if m.gun is None:
        return [aim.Phases(shots[i], shots[j], why="gun") for i, j in pairs], [], ()
    phases = aim.measure(path, shots, pairs, at, lambda v, t="": say(0.25 + 0.30 * v, t), stop, met=m, beep=beep)
    if stop():
        return None
    rows = []
    for n, s in enumerate(shots):
        if stop():
            return None
        say(0.55 + 0.15 * n / len(shots), _tr("Looking for targets"))
        rows.append(_at_shot(path, s, m, beep, next((r for r in old if r["hand"] and abs(r["t"] - s) < aim.SAME), None)))
    scene = None
    if metal:
        scene = _steel(path, shots, beep, m, rows, usual or steel.AIM, lambda v: say(0.55 + 0.20 * v, _tr("Looking for steel that falls")), stop)
        if stop():
            return None
    off = _offset(rows, usual)
    _choose(rows, off)
    if metal and off:
        _small_ones(path, m, rows, off, scene)
    if not follow(path, shots, beep, m, rows, off, range(len(rows)), lambda v, t="": say(0.75 + 0.25 * v, t), stop, scene):
        return None
    return phases, rows, off or ()


def _steel(path, shots, beep, m, rows, off, say, stop):
    """Put steel that went down among the candidates of the shot that felled it."""
    seen, scene = steel.look(lambda a, b: list(aim.frames(path, max(beep, a), b, WIDE, m.fps)), m.gun, shots, m.lag, off, 0.095, shots[-1] + 0.6, say, stop)
    for r, (g, falls) in zip(rows, seen):
        if r["hand"] or not g:
            continue
        if not r["g"]:
            r["g"] = [round(g[0], 4), round(g[1], 4)]
        for f in falls:
            late = f.at - r["t"] + m.lag
            if f.sure >= 1.4 and late <= 1.0:
                r.setdefault("fell", []).append([round(f.x - g[0] + r["g"][0], 4), round(f.sure, 1), round(f.y - g[1] + r["g"][1], 4),
                                                 f.kind, round(f.at, 3), round(f.base, 3)])
    return scene


def _picture(path, r, m):
    return next((f for t, f in aim.frames(path, r["p"] - 0.5 / m.fps, r["p"] + 0.5 / m.fps, WIDE, m.fps)), None)


NEAR = 0.028                        # steel that falls is this near where the gun points
STANDS = 0.0135                     # and a small target that doesn't, this near: there are often others beside it
CLEAR = 30.0                        # an outline has to stand out this much from what is round it


def _same(scene, a, b, else_=None):
    """Whether two things, seen in two pictures, are in one place on the range. Each: [x, _, y, _, when it fell, the picture]."""
    if a[5] == b[5]:
        M = np.array([[1, 0, 0], [0, 1, 0.0]])
    else:
        x, y, z = a[0] * WIDE, a[2] * WIDE, 0.1 * WIDE
        M = scene.way(b[5], a[5], tuple(int(v) for v in (x - z, y - z, x + z, y + z))) if a[5] in scene.kept and b[5] in scene.kept else None
    if M is None:
        return abs(a[4] - b[4]) < 0.03 if else_ is None else else_
    u, v = M @ [a[0] * WIDE, a[2] * WIDE, 1.0]
    return np.hypot(u / WIDE - b[0], v / WIDE - b[2]) < 0.0085


def _own_falls(rows, off, scene) -> Dict[int, list]:
    """Each thing that fell, given to the one shot that felled it.

    The shots before and after see it fall too, or find it still on its way down. So what was seen in the same place is
    one thing, and it belongs to the shot that was aimed at it."""
    things: List[List[tuple]] = []                      # [(the shot, how far from its aim, what was seen), ...]
    for n, r in enumerate(rows):
        for f in r.get("fell", ()) if r["g"] and not r["hand"] else ():
            d = float(np.hypot(f[0] - r["g"][0] - off[0], f[2] - r["g"][1] - off[1]))
            if d > 0.06:
                continue
            g = next((q for q in things if any(n - k < 3 and _same(scene, f, e) for k, _, e in q)), None)
            if g is None:
                things.append([(n, d, f)])
            else:
                g.append((n, d, f))
    best: Dict[int, tuple] = {}
    for g in things:
        when = min(f[4] for _, _, f in g)
        may = [q for q in g if q[1] < NEAR and rows[q[0]]["t"] < when + 0.12]
        if not may:
            continue
        n, d, f = min(may, key=lambda q: q[1])
        sure = max(q[2][1] for q in g) / 10 - d / NEAR
        if n not in best or sure > best[n][0]:
            best[n] = sure, f
    return {n: f for n, (_, f) in best.items()}


def _small_ones(path, m, rows, off, scene):
    """Steel, and targets too far off to be found by their shape alone: what is there where the gun points."""
    own = _own_falls(rows, off, scene)
    metal = len(own) >= 2 or any(q[0] in review.STEEL for v in taste().looks.values() for q in v)
    for n, r in enumerate(rows):
        if r["hand"] or not r["g"]:
            continue
        x, y = r["g"][0] + off[0], r["g"][1] + off[1]
        c = r["c"][r["pick"]] if r["pick"] >= 0 else None
        if c and max(abs(c[0] - x) / c[2], abs(c[1] - y) / c[3]) < (1.3 if n not in own else 0.9):
            continue                                    # on a large target
        if c and not metal:
            continue
        img = _picture(path, r, m)
        if img is None:
            continue
        got = None
        if n in own:
            f = own[n]
            got = steel.what(img, (f[0], f[2]), 0.006, ("popper", "plate"), (0.004, 0.02))
            if got and got[0] == "popper" != f[3] and got[2] < CLEAR:     # not clearly one, and it fell like a plate
                got = steel.what(img, (f[0], f[2]), 0.006, ("plate",), (0.004, 0.02))
            if not got or got[2] < 8:        # hardly to be seen, but it did fall
                got = (f[3], [f[0], f[2], 0.005, 0.005 * steel.TALL[f[3]]], 8.0, [], 0.0)
        elif metal or c is None:
            got = steel.what(img, (x, y), NEAR)
            if got:
                (u, v, _, h), lean = got[1], got[4]         # a popper is high: near any part of it will do
                v2 = float(np.clip(y, v - 0.65 * h, v + 0.5 * h)) if got[0] == "popper" else v
                if np.hypot(u + (v - v2) * lean - x, v2 - y) > STANDS:
                    got = None
            if got and (got[2] < CLEAR or got[0] in review.STEEL and not metal):
                got = None
        if got:
            r["c"].append(list(got[1]))
            r.update(pick=len(r["c"]) - 1, kind=got[0], look=got[3], lean=got[4], steel=1, down=int(n in own))
        elif c and max(abs(c[0] - x) / c[2], abs(c[1] - y) / c[3]) > 2.0:
            r["pick"] = -1                              # with steel about, it isn't simply the nearest paper
            r.pop("kind", None)
    # steel that is still there at a later shot wasn't hit by this one
    up = [n for n, r in enumerate(rows) if r.get("steel") and not r.get("down") and not r["hand"] and r.get("kind") in review.STEEL]
    for a, b in zip(up, up[1:]):
        p, q = ([c[0], 0, c[1], "", 0, _seen_at(scene, rows[n]["p"])] for n in (a, b) for c in [rows[n]["c"][rows[n]["pick"]]])
        if p[5] is not None and q[5] is not None and _same(scene, p, q, False):
            rows[a]["pick"] = -1
            rows[a].pop("kind")


def _seen_at(scene, t):
    return min((k for k in scene.kept if abs(k - t) < 0.06), key=lambda k: abs(k - t), default=None) if scene else None


def _at_shot(path, s, m, beep, hand) -> dict:
    """The gun and what could be targets just before a shot. Two pictures are tried: one may be blurred."""
    e = s - m.lag
    row = {"t": s, "g": [], "c": [], "pick": -1, "hand": 0, "was": -1, "since": None, "from": None, "p": round(e - 1.5 / m.fps, 4)}
    if hand:
        return {**hand, "t": s, "since": None, "from": None}
    frames = [(t, f) for t, f in aim.frames(path, max(beep, e - 0.13), max(beep, e), WIDE, m.fps) if t < e - 0.4 / m.fps]

    def look(q):
        t, f = q
        pk = m.gun.peaks(f, 1)
        if pk and pk[0][0] >= aim.SURE:
            x, y = pk[0][1], pk[0][2]
            return [round(x, 4), round(y, 4)], shapes(f, (x - 0.03, y - 0.07), 0.20), t
    with ThreadPoolExecutor(max_workers=3) as pool:
        seen = [q for q in pool.map(look, frames[-3:]) if q]
    if not seen:
        return row
    # Put together from all of them, by where things are from the gun: what one picture misses, another has.
    (g, _, row["p"]), all_ = seen[-1], []
    for at, c, _ in reversed(seen):
        for q in c:
            q = [round(q[0] - at[0] + g[0], 4), round(q[1] - at[1] + g[1], 4), *q[2:]]
            if all(np.hypot(q[0] - o[0], q[1] - o[1]) > 0.6 * max(q[3], o[3]) for o in all_):
                all_.append(q)
    all_.sort(key=lambda q: np.hypot(q[0] - g[0] + 0.03, q[1] - g[1] + 0.08))
    row["g"], row["c"] = g, all_[:KEEP]
    return row


def _in_turn(pool, fn, items):
    """As map, but a few at a time: most are never asked for, since the aim leaves the target long before the start."""
    n = pool._max_workers
    for k in range(0, len(items), n):
        yield from pool.map(fn, items[k:k + n])


def follow(path, shots, beep, m, rows, off, which, progress=None, cancel=None, scene=None) -> bool:
    """Back from each shot until the aim wasn't on the target. Puts the moment in the rows; False if cancelled."""
    say, stop = progress or (lambda v, t="": None), cancel or (lambda: False)
    which = [n for n in which if rows[n]["pick"] >= 0 and rows[n]["g"] and off]
    pool = ThreadPoolExecutor(max_workers=max(2, min(8, (os.cpu_count() or 4) - 1)))
    try:
        for k, n in enumerate(which):
            if stop():
                return False
            say(k / len(which), _tr("Following the aim back from each shot"))
            r = rows[n]
            e = shots[n] - m.lag
            begin = max(beep, (shots[n - 1] if n else beep) - m.lag, e - LOOK_BACK)
            c = r["c"][r["pick"]]
            if r.get("kind") in review.STEEL:
                _back(path, m, r, c, off, begin, e, pool, scene)
                continue
            got = [(t, f) for t, f in aim.frames(path, begin, e, WIDE, m.fps) if begin <= t < e - 0.2 / m.fps]

            def look(q):
                t, f = q
                pk = m.gun.peaks(f, 1)
                if not pk or pk[0][0] < aim.SURE:
                    return t, None, []
                x, y = pk[0][1] + off[0], pk[0][2] + off[1]
                return t, (x, y), [s for s in shapes(f, (x, y)) if 0.55 < s[2] / c[2] < 1.7 and 0.55 < s[3] / c[3] < 1.7]
            last, since, lost, whole, r["lost"] = None, None, e, True, 0
            swung = False
            own = (c[0] - r["g"][0] - off[0], c[1] - r["g"][1] - off[1])
            # How far beside the middle it was at the shot is partly the aim and partly the head, tilted or turned.
            # Which is which can't be seen, so the difference is split.
            mid = (own[0] / 2, own[1] / 2)
            for t, p, found in _in_turn(pool, look, got[::-1]):
                near = [(s[0] - p[0], s[1] - p[1]) for s in found] if p else []
                ref = last or own
                step = [np.hypot(d[0] - ref[0], d[1] - ref[1]) for d in near]
                near = [d for d, far in zip(near, step) if far < 0.05]
                if not near:
                    # A fast swing takes it that far in a frame or two. And a gun that doesn't look as it does at the
                    # shots is on its way up or across: nobody aims with it yet.
                    swung = swung or p is None or any(far < 0.14 for far in step)
                    if lost - t > LOST:
                        # the gun there and the target not: when the aim came on isn't known
                        whole, r["lost"] = False, 0 if swung else 1
                        break
                    continue
                swung = False
                last = min(near, key=lambda d: np.hypot(d[0] - ref[0], d[1] - ref[1]))
                if abs(last[0] - mid[0]) > EDGE * c[2] or abs(last[1] - mid[1]) > EDGE * c[3]:
                    whole = False
                    break
                since = lost = t
            r["from"] = round(begin + m.lag, 4)
            if since is not None and since - begin >= LOST and whole:
                whole, r["lost"] = False, 1                     # lost at the very start
            r["since"] = None if since is None or r["lost"] else round(begin + m.lag if whole and since - begin < LOST else since + m.lag, 4)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return True


def _back(path, m, r, c, off, begin, e, pool, scene=None):
    """As follow, for a target that is too small to be found in each picture by itself: it stands still, so where it is
    follows from everything round it."""
    r["since"], r["lost"], r["from"] = None, 1, round(begin + m.lag, 4)
    if scene is None:
        scene = steel._Scene(lambda a, b: list(aim.frames(path, a, b, WIDE, m.fps)), m.gun, 1 / 21)
        scene.get(begin, e - 0.2 / m.fps, pool)
    times = [t for t in sorted(scene.kept) if begin <= t < e - 0.2 / m.fps]
    base = min((t for t in times if scene.kept[t][2]), key=lambda t: abs(t - r["p"]), default=None)
    if base is None:
        return
    g = scene.kept[base][2]
    c = [c[0] - r["g"][0] + g[0], c[1] - r["g"][1] + g[1], *c[2:]] if abs(base - r["p"]) < 0.06 else c
    z = 0.10 * steel.WIDE
    x, y = c[0] * steel.WIDE, c[1] * steel.WIDE
    box = tuple(int(v) for v in (x - z, y - z, x + z, y + z))
    own = (c[0] - g[0] - off[0], c[1] - g[1] - off[1])
    rx, ry = max(EDGE * c[2], 0.014), max(EDGE * c[3], 0.014)       # the aim isn't known better than this
    since, lost, whole = None, times[-1], True
    for t in reversed(times):
        g, M = scene.kept[t][2], np.array([[1, 0, 0], [0, 1, 0.0]]) if t == base else scene.way(t, base, box)
        if g is None or M is None:
            if lost - t > LOST:
                whole = False
                if g is None:
                    r["lost"] = 0
                break
            continue
        u, v = M @ [x, y, 1.0]
        dx, dy = u / steel.WIDE - g[0] - off[0] - own[0] / 2, v / steel.WIDE - g[1] - off[1] - own[1] / 2
        if abs(dx) > rx or abs(dy) > ry:
            whole, r["lost"] = False, 0
            break
        since = lost = t
    if since is not None and whole and since - begin < LOST:
        r["lost"] = 0
        r["since"] = round(begin + m.lag, 4)
    elif since is not None and not r["lost"]:
        r["since"] = round(since + m.lag, 4)


# ------------------------------------------------------------------ in the project
@dataclass
class Seen:
    """What is known of one shot."""
    size: float = 0.0               # how wide the target is, as part of the picture's width. 0: not known
    held: Optional[float] = None    # seconds the aim was on it before the shot
    whole: bool = False             # ever since the shot before, or the beep: it may have been longer
    why: str = ""
    by_hand: bool = False
    row: Optional[dict] = None
    kind: str = ""                  # paper, popper or plate
    fell: bool = False              # seen to go down after the shot

    @property
    def small(self) -> bool:
        return 0 < self.size < SMALL_TARGET


def of(track) -> Dict[int, Seen]:
    """What is known of each shot there is now. A shot that isn't there has no target, and one that was moved keeps
    the moment the aim came on."""
    shots, out = track.sorted_shots() if track.beep_time is not None else [], {}
    kinds = review.targets(track)
    for r in track.aimed:
        i = next((k for k, s in enumerate(shots) if abs(s - r["t"]) < aim.SAME), None)
        if i is None or i in out:
            continue
        before = shots[i - 1] if i else track.beep_time
        q = Seen(by_hand=bool(r["hand"]), row=r)
        if r["pick"] < 0:
            q.why = "said" if r["hand"] else "none" if r["g"] else "gun"
        else:
            c = r["c"][r["pick"]]
            q.size, q.kind, q.fell = 2 * c[2], kinds[i], bool(r.get("down"))
            if r["since"] is None:
                q.why = "lost" if r.get("lost") else "off"
            else:
                q.whole = r["since"] <= max(before, r["from"] or 0.0) + 0.02
                q.held = max(0.0, shots[i] - max(r["since"], before))
        out[i] = q
    return out


def first_ones(track, seen: Optional[Dict[int, Seen]] = None) -> Dict[int, float]:
    """The time the aim was on the target before the first shot on each, where that was seen from its start. For the
    next shots on the same target it is the split, and says nothing new."""
    seen = of(track) if seen is None else seen
    if not seen:
        return {}
    kinds = review.sorts(track)
    return {i: q.held for i, q in seen.items() if q.held is not None and not q.whole and kinds[i] in ("first", "transition", "move")}


def _name(track) -> str:
    return f"{os.path.basename(track.video_path.replace(chr(92), '/'))}|{track.beep_time or 0:.1f}"


def _whose(track) -> str:
    sh = track.shooter
    return " ".join(f"{sh.first_name} {sh.last_name}".split()).casefold() or sh.name().casefold()


def remember(track) -> None:
    """Where the gun pointed in this run, for the next one. Only when enough shots agree, and the run was just measured."""
    m = _met.get(_key(track.video_path, track.sorted_shots(), track.gun_spot)) if len(track.gun_spot) == 3 else None
    on = [r for r in track.aimed if r["pick"] >= 0 and r["g"] and track.aim_off and np.hypot(
        r["c"][r["pick"]][0] - r["g"][0] - track.aim_off[0], r["c"][r["pick"]][1] - r["g"][1] - track.aim_off[1]) < 0.035]
    if m is None or m.gun is None or len(on) < 6:
        return
    # the place depends on where on the gun the user clicked, so what was clicked is kept with it
    w = base64.b64encode(m.gun.w.astype(np.float16).tobytes()).decode()
    taste().put_place(_whose(track), _name(track), [*track.aim_off, w, round(m.gun.usual, 2), round(m.gun.other, 2)])


def usual(track) -> List[list]:
    """What is remembered from this shooter's other runs, the latest last."""
    return [q for n, q in taste().places.get(_whose(track), {}).items() if n != _name(track)][-4:]


def _carried(m, path, shots, beep, known) -> Optional[Tuple[float, float]]:
    """Where targets should be from the gun in this run, by the runs before, or None when the gun isn't known again."""
    pics = []
    for s in list(shots)[::max(1, len(shots) // 8)]:
        e = s - m.lag
        pics += [f for t, f in aim.frames(path, max(beep, e - 0.10), max(beep, e - 0.03), WIDE, m.fps)][-1:]
    here = [(m.gun.peaks(f, 1) or [(0, 0, 0)])[0] for f in pics]
    out = []
    for x, y, w, usual_, other in known:
        w = np.frombuffer(base64.b64decode(w), np.float16).astype(np.float32).reshape(aim.SIDE, aim.SIDE, -1)
        old = aim.Gun(w, usual_, other, (0.5, 0.3), 1.0)
        d = []
        for f, h in zip(pics, here):
            p = (old.peaks(f, 1) or [(0, 0, 0)])[0]
            if h[0] >= aim.SURE and p[0] >= aim.SURE:
                d.append((p[1] - h[1], p[2] - h[2]))
        if len(d) >= max(4, 0.5 * len(pics)):
            mid = np.median(d, axis=0)
            if np.median(np.hypot(*(np.array(d) - mid).T)) < 0.010:
                out.append((x + mid[0], y + mid[1]))
    return tuple(float(v) for v in np.median(out, axis=0)) if out else None


def learn(track) -> bool:
    """What the corrections in this run say about targets in general."""
    rows, looks = [], []
    for q in of(track).values():
        r = q.row
        if not r["hand"]:
            continue
        if r["pick"] >= 0 and len(r["c"][r["pick"]]) >= 13:
            rows.append([1, *r["c"][r["pick"]][4:13]])
        if r.get("look") and r.get("kind") in review.TARGETS:
            looks.append([r["kind"], *r["look"]])
        if 0 <= r["was"] < len(r["c"]) and r["was"] != r["pick"] and len(r["c"][r["was"]]) >= 13:
            rows.append([0, *r["c"][r["was"]][4:13]])
    if looks or _name(track) in taste().looks:
        taste().put_looks(_name(track), looks)
    return taste().put(_name(track), rows) if rows or _name(track) in taste().rows else False


def correct(track, i: int, spot: Optional[Tuple[float, float]], img: Optional[np.ndarray] = None, kind: str = "") -> List[int]:
    """The user points out the target for shot i, in picture widths, or says with None that there wasn't one.

    kind: what it is, if that has been said. Then its outline is fitted there, however small it is.

    The other shots are gone through again with what that teaches. Returns the rows that have to be timed anew."""
    q = of(track).get(i)
    if q is None:
        return []
    r = q.row
    if not r["hand"]:
        r["was"] = r["pick"]
    r["hand"], r["since"] = 1, None
    for k in ("look", "lean", "steel", "down"):
        r.pop(k, None)
    if kind == "steel":                                 # which one it is can be seen
        seen = steel.what(img, spot, 0.014, ("popper", "plate")) if spot is not None and img is not None else None
        kind = seen[0] if seen else "plate"
    got = steel.fit(img, spot, kind, 0.014) if spot is not None and img is not None and kind in review.TARGETS else None
    if spot is None:
        r["pick"] = -1
        r.pop("kind", None)
    elif got and (kind in review.STEEL or not any(abs(c[0] - spot[0]) < 1.2 * c[2] and abs(c[1] - spot[1]) < 1.2 * c[3] for c in r["c"] if len(c) >= 13)):
        r["c"].append(list(got[0]))
        r.update(pick=len(r["c"]) - 1, kind=kind, look=got[2], lean=got[3])
    else:
        def under(c):
            return max(abs(c[0] - spot[0]) / c[2], abs(c[1] - spot[1]) / c[3])
        k = min(range(len(r["c"])), key=lambda k: under(r["c"][k]), default=None)
        if (k is None or under(r["c"][k]) > 1.6) and img is not None:       # not among those kept: look just there
            new = [c for c in shapes(img, spot, 0.10) if under(c) <= 1.6]
            if new:
                r["c"].append(min(new, key=under))
                k = len(r["c"]) - 1
        if k is None or under(r["c"][k]) > 1.6:
            # nothing that looks like a target to the app: taken as the user says, as large as they usually are here
            sizes = [s.size / 2 for s in of(track).values() if s.size] or [0.025]
            z = float(np.median(sizes))
            r["c"].append([round(spot[0], 4), round(spot[1], 4), round(z, 4), round(z * 1.2, 4)])
            k = len(r["c"]) - 1
        r["pick"], r["kind"] = k, kind or "paper"
    learn(track)
    off = _offset(track.aimed)
    moved = bool(off) and (not track.aim_off or np.hypot(off[0] - track.aim_off[0], off[1] - track.aim_off[1]) > 0.002)
    changed = set(_choose(track.aimed, off))
    track.aim_off = list(off or ())
    me = next(n for n, x in enumerate(track.aimed) if x is r)
    return sorted(range(len(track.aimed)) if moved else changed | {me})


def again(path, shots, beep, at, rows, off, which, progress=None, cancel=None) -> Optional[List[dict]]:
    """The rows with the chosen ones timed anew, after a correction. rows are copies: nothing in the project is touched."""
    say, stop = progress or (lambda v, t="": None), cancel or (lambda: False)
    # the project's rows belong to shots that may have been taken away since: those are left as they are
    pairs = [(n, next((k for k, s in enumerate(shots) if abs(s - rows[n]["t"]) < aim.SAME), None)) for n in which]
    pairs = [(n, k) for n, k in pairs if k is not None]
    fps = float(min(probe(path).fps or 30.0, 120.0))
    try:
        if len(pairs) > 5 or _key(path, shots, at) not in _met:
            aim.Film.load(path, beep, shots[-1] + 0.5 / fps, fps, None, stop)
        return None if stop() else _again(path, shots, beep, at, rows, off, pairs, say, stop)
    finally:
        aim.Film.now = None


def _again(path, shots, beep, at, rows, off, pairs, say, stop):
    m = _meeting(path, shots, at, beep, lambda v, t="": say(0.5 * v, t), stop)
    if m is None or m.gun is None:
        return None
    full = [dict(rows[next((n for n, k in pairs if k == j), 0)]) if any(k == j for _, k in pairs) else {"pick": -1, "g": []} for j in range(len(shots))]
    if not follow(path, shots, beep, m, full, off, [k for _, k in pairs], lambda v, t="": say(0.5 + 0.5 * v, t), stop):
        return None
    out = [dict(r) for r in rows]
    for n, k in pairs:
        out[n].update({q: full[k][q] for q in ("since", "from", "lost") if q in full[k]})
    return out
