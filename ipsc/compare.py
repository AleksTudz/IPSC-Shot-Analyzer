"""Two shooters on the same stage: where one of them gains time, and why.

The run is divided at the places both of them stood. Whatever one of them did in between, a stop
the other never made included, is counted in the part where it happened. So the parts always add
up to the real difference, whichever way each of them solved the stage.

Times are seconds from each shooter's own beep.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .i18n import N_, lower_first, named, tr as _tr
from . import autofind, review, scoring

STEP = 0.02
NEAR = 0.6                  # stops closer than this share of a shooter's height are the same place
ASPECT = 16 / 9


@dataclass
class Part:
    kind: str                       # "start", "move" or "place"
    name: str
    a: Tuple[float, float]
    b: Tuple[float, float]
    only: Tuple[int, int] = (0, 0)  # stops that just one of them made here

    def time(self, i: int) -> float:
        t = self.b if i else self.a
        return t[1] - t[0]

    @property
    def gain(self) -> float:
        """Seconds the first shooter gains here."""
        return self.time(1) - self.time(0)


@dataclass
class Side:
    track: object
    shots: List[float]
    end: float                                  # the last shot, or the last arrival when no shots are known
    stops: List[list] = field(default_factory=list)          # [arrive, leave, x, y]
    path: Optional[np.ndarray] = None           # t, how far they have moved


def _stops(track) -> List[list]:
    """Where they stood, from the beep on. Standing in two spots within reach of each other is one place."""
    beep, stops = track.beep_time, track.trace_stops
    if not stops and track.trace_full:
        stops = autofind.major(track.trace_full, track.trace_size)[1]
    out: List[list] = []
    for a, b, x, y in stops:
        if b <= beep:
            continue
        q = [a - beep, b - beep, x, y]
        if out and q[0] - out[-1][1] < 0.5 and _far(out[-1], q) < NEAR * _size(track):
            w0, w1 = out[-1][1] - out[-1][0], q[1] - q[0]
            out[-1] = [out[-1][0], q[1]] + [(u * w0 + v * w1) / max(1e-6, w0 + w1) for u, v in zip(out[-1][2:], q[2:])]
        else:
            out.append(q)
    return out


def _size(track) -> float:
    return max(0.05, min(float(track.trace_size or 0.1), 0.25))


def _far(p, q) -> float:
    return float(np.hypot((p[2] - q[2]) * ASPECT, p[3] - q[3]))


def _side(track) -> Side:
    shots = track.rel_shots()
    stops = _stops(track)
    s = Side(track, shots, shots[-1] if shots else 0.0, stops)
    pts = [(t - track.beep_time, x, y) for t, x, y in (track.trace_full or track.trace) if t >= track.beep_time]
    if len(pts) > 1:
        p = np.array(pts, float)
        s.path = np.stack([p[:, 0], np.r_[0.0, np.cumsum(np.hypot(np.diff(p[:, 1]) * ASPECT, np.diff(p[:, 2])))]], 1)
    return s


def _pair(a: Sequence[list], b: Sequence[list], near: float) -> List[Tuple[int, int]]:
    """The places both of them stood, in the order they came to them: as many as possible, then the closest."""
    best = {(i, j): (0, 0.0, None) for i in range(len(a) + 1) for j in range(len(b) + 1)}
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            opts = [(*best[i - 1, j][:2], "a"), (*best[i, j - 1][:2], "b")]
            d = _far(a[i - 1], b[j - 1])
            if d < near:
                n, far, _ = best[i - 1, j - 1]
                opts.append((n + 1, far - d, "both"))
            best[i, j] = max(opts, key=lambda o: o[:2])
    out, i, j = [], len(a), len(b)
    while i and j:
        step = best[i, j][2]
        if step == "both":
            out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif step == "a":
            i -= 1
        else:
            j -= 1
    return out[::-1]


class Comparison:
    """What there is to say about two runs. None of the drawing."""

    def __init__(self, first, second, lined_up: bool = True):
        self.tracks = (first, second)
        self.sides = (_side(first), _side(second))
        self.parts: List[Part] = []
        self.by = ""                    # "film": from where they stood. "shots": from the pauses between shots
        self.places = tuple(review.places(t) for t in self.tracks)
        if lined_up and all(len(s.stops) > 1 for s in self.sides):
            self._by_film()
        if not self.parts and all(s.shots for s in self.sides):
            self._by_shots()
        self.limit = review.limit(*(review.inner(t, p) for t, p in zip(self.tracks, self.places)))
        self._t, self._lead = self._leads() if self.parts else (np.zeros(1), np.zeros(1))

    # ------------------------------------------------------------------ dividing the run
    def _by_film(self):
        A, B = self.sides
        both = bool(A.shots and B.shots)
        near = NEAR * max(_size(self.tracks[0]), _size(self.tracks[1]))
        # the first stop is where they wait for the beep, whether or not they put their feet the same
        sa, sb = ([q for q in s.stops if not both or q[0] < s.end] for s in (A, B))
        wait = [q[0][1] if q and q[0][0] <= 0.2 else 0.0 for q in (sa, sb)]
        ra, rb = (q[1:] if q and q[0][0] <= 0.2 else q for q in (sa, sb))
        pairs = _pair(ra, rb, near)
        if not pairs:
            return
        if not both:
            # no shots to end on: the last thing both are known to do is to arrive at the last shared place
            A.end, B.end = ra[pairs[-1][0]][0], rb[pairs[-1][1]][0]
        # Where they start is a position of its own only if somebody shot from there.
        n = int(any(s.shots and s.shots[0] <= w for s, w in zip(self.sides, wait)))
        cuts = [("start", N_("Position 1, the start") if n else N_("Start"), min(wait[0], A.end), min(wait[1], B.end))] \
            if max(wait) > 0 else []
        at = [-1, -1]
        for i, j in pairs:
            n += 1
            only = (i - at[0] - 1, j - at[1] - 1)
            cuts.append(("move", f"To position {n}", ra[i][0], rb[j][0], only))
            cuts.append(("place", f"Position {n}", min(ra[i][1], A.end), min(rb[j][1], B.end)))
            at = [i, j]
        if both:
            only = (len(ra) - at[0] - 1, len(rb) - at[1] - 1)
            if any(only):                          # someone went on to places of their own
                cuts.append(("move", N_("After that"), A.end, B.end, only))
            else:                                  # it ends with the last shot, wherever they went then
                cuts[-1] = (*cuts[-1][:2], A.end, B.end)
        else:
            cuts.pop()
        self.by = "film"
        self._cut(cuts)

    def _by_shots(self):
        A, B = self.sides
        pa, pb = self.places
        cuts = [("start", N_("First shot"), A.shots[0], B.shots[0])]
        if len(pa) == len(pb):
            for k, (p, q) in enumerate(zip(pa, pb)):
                if k:
                    cuts.append(("move", f"To position {k + 1}", A.shots[p.first], B.shots[q.first]))
                cuts.append(("place", f"Position {k + 1}", A.shots[p.last - 1], B.shots[q.last - 1]))
        else:
            cuts.append(("move", N_("The rest"), A.end, B.end, (len(pa), len(pb))))
        self.by = "shots"
        self._cut(cuts)

    def _cut(self, cuts):
        a = b = 0.0
        for kind, name, ta, tb, *only in cuts:
            ta, tb = max(a, ta), max(b, tb)
            self.parts.append(Part(kind, name, (a, ta), (b, tb), only[0] if only else (0, 0)))
            a, b = ta, tb

    # ------------------------------------------------------------------ who leads, moment by moment
    def _far_along(self, i: int, t: np.ndarray) -> np.ndarray:
        """How much of the stage is behind them: whole parts, and on the way somewhere the share of the way."""
        s, u = self.sides[i], np.zeros(len(t))
        for k, part in enumerate(self.parts):
            t0, t1 = part.b if i else part.a
            here = (t >= t0) & (t < t1)
            if part.kind == "move" and t1 > t0:
                x = t[here]
                f = (x - t0) / (t1 - t0)
                if s.path is not None:
                    d0, d1, d = (np.interp(q, s.path[:, 0], s.path[:, 1]) for q in (t0, t1, x))
                    if d1 - d0 > 1e-6:
                        f = (d - d0) / (d1 - d0)
                u[here] = k + np.clip(f, 0, 0.999)
            else:
                u[here] = k                      # in a place nobody gets anywhere until they leave it
            u[t >= t1] = k + 1
        return np.maximum.accumulate(u)

    def _leads(self):
        ends = [p[-1] for p in (self.parts[-1].a, self.parts[-1].b)]
        t = np.arange(0.0, max(ends) + 1.0, STEP)
        u = [self._far_along(i, t) for i in (0, 1)]
        lead, eps = np.zeros(len(t)), 1e-9
        for n, now in enumerate(t):
            ua, ub = u[0][n], u[1][n]
            if ua >= len(self.parts) and ub >= len(self.parts):
                lead[n] = ends[1] - ends[0]
                continue
            hi = 0 if ua > ub + eps else 1 if ub > ua + eps else None
            k = int(min(ua, ub))
            part = self.parts[k]
            into = (part.a[0], part.b[0])
            if hi is None or min(ua, ub) == k:
                # The one behind is in a place. The lead is what it was when they came there, until the
                # other has left; from then on it grows for as long as they stay.
                came = into[1] - into[0]
                if hi is None:
                    lead[n] = came if k and part.kind != "start" else 0.0
                    continue
                left = now - (part.b if hi else part.a)[1]
                lead[n] = (1 if hi == 0 else -1) * max(left, came if hi == 0 else -came, 0.0)
            else:
                # on the way: how long ago was the other one here?
                there = np.searchsorted(u[hi], min(ua, ub) - eps)
                lead[n] = (1 if hi == 0 else -1) * max(0.0, now - t[min(there, len(t) - 1)])
        return t, lead

    def lead(self, t: float) -> float:
        """Seconds the first shooter is ahead at the same place on the stage. Minus: behind."""
        return float(np.interp(t, self._t, self._lead)) if t > 0 else 0.0

    @property
    def end(self) -> float:
        return max(self.parts[-1].a[1], self.parts[-1].b[1]) if self.parts else 0.0

    @property
    def total(self) -> float:
        return sum(p.gain for p in self.parts)

    def best(self) -> float:
        """The faster of the two in every part, put together."""
        return sum(min(p.time(0), p.time(1)) for p in self.parts)

    # ------------------------------------------------------------------ figures
    def shots_in(self, k: int, i: int, until: float = 1e9) -> List[float]:
        t0, t1 = self.parts[k].b if i else self.parts[k].a
        last = k == len(self.parts) - 1
        first = self.by == "shots" and self.parts[k].kind == "place"
        # with only the shots to go by, a position runs from its first shot to its last
        lo = (lambda s: s >= t0 - 1e-6) if first else (lambda s: s > t0 + 1e-6)
        hi = (lambda s: s <= t1 + 1e-6) if first or last or self.by == "film" else (lambda s: s < t1 - 1e-6)
        return [s for s in self.sides[i].shots if lo(s) and hi(s) and s <= until]

    def part_value(self, key: str, k: int, i: int, until: float = 1e9) -> Optional[float]:
        s = self.shots_in(k, i, until)
        t0, t1 = self.parts[k].b if i else self.parts[k].a
        other = self._not_shooting(i)
        g = [b - a for a, b in zip(s, s[1:]) if b not in other]
        ours = self._said(i)
        split = [review.is_split(b - a, self.limit, ours.get(b, "")) for a, b in zip(s, s[1:]) if b not in other]
        if key == "reload":
            q = [b - a for a, b in zip([0.0] + self.sides[i].shots, self.sides[i].shots) if b in s and other.get(b) == "R"]
            return sum(q) if q else None
        if key == "shots":
            return float(len(s))
        if key == "first":
            return s[0] - t0 if s and self.by == "film" and t0 > 0 else None
        if key == "average":
            return mean(g) if g else None
        if key == "split":
            q = [x for x, y in zip(g, split) if y]
            return mean(q) if q else None
        if key == "transition":
            q = [x for x, y in zip(g, split) if not y]
            return mean(q) if q else None
        if key == "shooting":
            return s[-1] - s[0] if len(s) > 1 else None
        if key == "leave":
            last = k == len(self.parts) - 1
            return t1 - s[-1] if s and until >= t1 and self.by == "film" and not last else None
        if key == "extra":
            n = self._needed(k, i)
            return float(len(s) - n) if n and s else None
        return None

    def _not_shooting(self, i: int) -> Dict[float, str]:
        """The shots that came after a reload or a malfunction, and which."""
        return {t: v for t, v in self._said(i).items() if v in "RJG"}

    def _said(self, i: int) -> Dict[float, str]:
        s = self.sides[i].shots
        return {s[k]: v for k, v in review.before(self.tracks[i]).items()}

    def _needed(self, k: int, i: int) -> int:
        """How many shots this part takes, when that has been said for the positions."""
        s = set(self.shots_in(k, i))
        rel = self.sides[i].shots
        return sum(p.needed for p in self.places[i] if s and set(rel[p.first:p.last]) & s
                   and rel[p.first] in s)

    def times(self, i: int, until: float = 1e9) -> Dict[str, float]:
        """What the time went to, up to a moment."""
        t, out, past = self.tracks[i], dict.fromkeys(review.TIMES, 0.0), 0.0
        for g, k in zip(review.gaps(t), review.sorts(t, self.places[i], self.limit)):
            out[k] += max(0.0, min(g, until - past))
            past += g
        return out

    def standing(self, i: int, until: float = 1e9) -> Optional[float]:
        """Seconds spent standing in a place, up to a moment."""
        s = self.sides[i]
        if not s.stops:
            return None
        stop = min(until, s.end)
        return sum(max(0.0, min(b, stop) - max(a, 0.0)) for a, b, *_ in s.stops)

    # ------------------------------------------------------------------ why
    def why(self) -> Optional[dict]:
        """The difference in hit factor, divided exactly into time and points.

        Each of the two is taken with the other shooter's figures as well as with their own, and the
        mean of the two is used, so it does not matter who is called the first.
        """
        a, b = self.tracks
        ta, tb = a.result_time(), b.result_time()
        pa, pb = (max(float(t.shooter.score), 0.0) for t in self.tracks)
        if min(ta, tb) <= 0 or max(pa, pb) <= 0 or a.shooter.dq or b.shooter.dq:
            return None
        points = ((pa - pb) / ta + (pa - pb) / tb) / 2
        time = (pa + pb) / 2 * (1 / ta - 1 / tb)
        rate = (pa + pb) / 2 / (ta * tb)                 # hit factor for each second gained
        rows = {}
        if self.sides[0].shots and self.sides[1].shots:
            x, y = self.times(0), self.times(1)
            rows = {k: (y[k] - x[k]) * rate for k in x if x[k] or y[k]}
            rest = time - sum(rows.values())
            if abs(rest) > 0.005:                        # the RO's timer against the film
                rows["timer"] = rest
        return {"hf": (pa / ta, pb / tb), "gain": pa / ta - pb / tb, "time": time, "points": points, "rows": rows,
                "rate": rate}


def of(project, mapped=None) -> Optional[Comparison]:
    """The project's two shooters compared, or None. `mapped` is the second one laid over the first one's bay."""
    tr = project.tracks[:2]
    if project.mode != "sbs" or len(tr) < 2 or any(t.beep_time is None for t in tr):
        return None
    c = Comparison(tr[0], mapped or tr[1], mapped is not None)
    return c if c.parts else None


def sentence(c: Comparison) -> str:
    """The outcome in a line or two."""
    names = [t.shooter.name() for t in c.tracks]
    lead = c.total
    if abs(lead) < 0.05:
        out = _tr("They are even on time.")
    else:
        w = 0 if lead > 0 else 1
        sign = 1 if w == 0 else -1
        ends = all(s.shots for s in c.sides)
        out = _tr("{0} is {1:.2f} s faster", names[w], abs(lead)) + ("." if ends else _tr(", as far as the film can tell."))
        big = max(c.parts, key=lambda p: p.gain * sign)
        if big.gain * sign > 0.05 and len(c.parts) > 1:
            out += _tr(" Most is gained here: {0}, {1:.2f} s.", lower_first(named(big.name, _tr)), big.gain * sign)
    w = c.why()
    if w and abs(w["gain"]) > 0.005:
        k = 0 if w["gain"] > 0 else 1
        s = 1 if k == 0 else -1
        out += (_tr(" {0} wins by {1:.2f} in hit factor: {2:+.2f} from time and {3:+.2f} from points.", names[k],
                    abs(w['gain']), w['time'] * s, w['points'] * s)).replace("-", "−")
    return out


FIELDS = {"shots": N_("Shots"), "extra": N_("Extra shots"), "first": N_("Arriving to first shot"), "split": N_("Average split"),
          "transition": N_("Average transition"), "average": N_("Average between shots"), "shooting": N_("First to last shot"),
          "leave": N_("Last shot to leaving"), "reload": N_("Reload")}
WHOLE = {"cmp_first": N_("First shot"), "cmp_split": N_("Time in splits"), "cmp_transition": N_("Time in transitions"),
         "cmp_move": N_("Time between positions"), "cmp_reload": N_("Average reload"), "cmp_reloads": N_("Reloads"), "cmp_standing": N_("Time standing"), "cmp_running": N_("Time moving"),
         "cmp_avg_split": N_("Average split"), "cmp_avg_transition": N_("Average transition"), "cmp_extra": N_("Extra shots"),
         "cmp_places": N_("Positions"), "cmp_hf": N_("Hit factor so far"), "cmp_pct": N_("Stage %")}

N_("Position {0}"), N_("To position {0}")        # the parts named with a number, put together by i18n.named
MORE_IS_BETTER = {"hit_factor", "points", "points_pct", "alpha", "alpha_pct", "hits", "cmp_hf", "cmp_pct", "shots",
                  "shots_per_sec", "dmr_final", "dmr_points", "dmr_hits", "dmr_time_bonus", "dmr_left", "idpa_zeros"}
NO_WINNER = {"shots", "shots_fired", "shots_of_total", "shots_of_min", "min_shots", "max_points",
             "cmp_places", "cmp_reloads", "run_time", "shot_time", "acdm", "hits"}


def whole_value(c: Comparison, key: str, i: int, t: float) -> Tuple[Optional[float], str]:
    """(number, as text) for one of WHOLE at a moment of the run."""
    from . import hitfactor
    tr, side = c.tracks[i], c.sides[i]
    v, d, unit = None, 2, " s"
    if key == "cmp_first":
        v = side.shots[0] if side.shots and t >= side.shots[0] else None
    elif key in ("cmp_split", "cmp_transition", "cmp_move"):
        v = c.times(i, t)[key[4:]] if side.shots else None
    elif key in ("cmp_reload", "cmp_reloads"):
        q = [r["time"] for r in review.reloads(tr, c.places[i]) if side.shots[r["shot"]] <= t + 1e-9]
        if key == "cmp_reloads":
            v, d, unit = float(len(q)), 0, ""
        else:
            v = mean(q) if q else None
    elif key == "cmp_standing":
        v = c.standing(i, max(0.0, t))
    elif key == "cmp_running":
        s = c.standing(i, max(0.0, t))
        v = None if s is None else max(0.0, min(max(t, 0.0), side.end) - s)
    elif key in ("cmp_avg_split", "cmp_avg_transition"):
        at = 0.0
        g = []
        for q, k in zip(review.gaps(tr), review.sorts(tr, c.places[i], c.limit)):
            at += q
            if at <= t + 1e-9 and k == key[8:]:
                g.append(q)
        v = mean(g) if g else None
    elif key == "cmp_extra":
        rows = [p for p in c.places[i] if p.needed]
        v = float(sum(max(0, sum(s <= t for s in side.shots[p.first:p.last]) - p.needed) for p in rows)) if rows else None
        d, unit = 0, ""
    elif key == "cmp_places":
        # where they shot from; without shots, where they stood, apart from where they waited for the beep
        n = [p for p in c.places[i] if side.shots[p.first] <= t] if side.shots else [q for q in side.stops if 0.2 < q[0] <= t]
        v, d, unit = float(len(n)), 0, ""
    elif key in ("cmp_hf", "cmp_pct"):
        r = hitfactor.run_of(tr)
        unit = ""
        if r is not None:
            v = r.at(t)
            if key == "cmp_pct":
                # of the stage winner, so only when that is known
                known = float(tr.shooter.stage_best_hf or 0)
                v, d, unit = (100 * v / max(known, tr.hit_factor()) if known > 0 else None), 1, " %"
    return v, "–" if v is None else f"{v:.{d}f}{unit}"


def gain(key: str, a: Optional[float], b: Optional[float]) -> Optional[float]:
    """How much better the first one is on this figure. None where neither is better."""
    if a is None or b is None or key in NO_WINNER:
        return None
    return a - b if key in MORE_IS_BETTER else b - a
