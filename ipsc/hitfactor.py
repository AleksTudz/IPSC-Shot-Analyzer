"""The hit factor as it develops during a run: points so far over time so far.

Only the totals are known, not which shot hit what. So the hits are spread evenly over the shots,
the same way every time, and the penalties with them. It is an estimate on the way, and exactly
the entered hit factor at the last shot.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from typing import List, Optional, Sequence, Tuple

from . import review, scoring

LOW, HIGH = 0.50, 0.85      # of what the scale is measured against: red below, green above
FADE_S = 1.0                # how fast the pace forgets a hit
LAND_S = 0.7                # and how long it takes to settle on the result after the last shot
SLOW_S = 0.18               # how long a needle takes to get there


def spread(shooter, shots: int, kinds: Sequence[str] = ()) -> List[float]:
    """Points for each shot in turn, penalties included. Adds up to the shooter's own points.

    With `kinds`, what each shot was is known, and only what no shot accounts for is spread.
    """
    if shots <= 0:
        return []
    if len(kinds) == shots and all(kinds):
        out = [review.value(shooter, k) for k in kinds]
        loose = (max(0, shooter.mike - kinds.count("M")) + max(0, shooter.no_shoot - kinds.count("N"))
                 + shooter.procedurals)
        for j in range(int(loose)):
            out[int((j + 0.7) * shots / loose)] -= 10.0
        left = max(float(shooter.score), 0.0) - sum(out)
        return [v + left / shots for v in out]
    _, c, d = scoring.hit_values(shooter)
    kinds = [(c, shooter.charlie), (d, shooter.delta), (-10.0, shooter.mike)]
    hits = shooter.alpha + shooter.charlie + shooter.delta + shooter.mike
    if hits:
        # more shots than hits are make-up shots, which bring nothing
        kinds.append((0.0, max(0, shots - hits)))
    kinds = [(v, int(n)) for v, n in kinds if n > 0]
    # the ones that are not an A, mixed with each other and then among the As
    rest = [v for _, _, v in sorted(((j + 0.5) / n, i, v) for i, (v, n) in enumerate(kinds) for j in range(n))]
    row = [5.0] * max(hits, shots if hits else 0)
    for i, v in enumerate(rest):
        row[int((i + 0.7) * len(row) / len(rest))] = v
    out = [0.0] * shots
    for i, v in enumerate(row):                     # more hits than shots: some shots bring several
        out[int(i * shots / len(row))] += v
    more = int(shooter.no_shoot + shooter.procedurals) if hits else 0
    for j in range(more):
        out[int((j + 0.7) * shots / more)] -= 10.0
    # points entered by hand, or without any hits: what is left over is shared by all
    left = max(float(shooter.score), 0.0) - sum(out)
    return [v + left / shots for v in out]


class Run:
    """One shooter's hit factor over time."""

    def __init__(self, track):
        self.track, sh = track, track.shooter
        self.shots = track.rel_shots()
        self.end = self.shots[-1] if self.shots else 0.0
        self.final = track.hit_factor()
        self.values = spread(sh, len(self.shots), review.filled(track) if track.shot_marks else ())
        self.points, total = [], 0.0
        for v in self.values:
            total += v
            self.points.append(total)
        # the RO's timer and the film differ a little; it has to come out on the official time
        self.k = track.result_time() / self.end if self.end > 0 else 1.0
        hits = sh.alpha + sh.charlie + sh.delta + sh.mike
        self.max_points = 5 * hits
        self.known = bool(self.shots) and self.end > 0 and not sh.dq and (hits > 0 or sh.score > 0)

    def points_at(self, t: float) -> float:
        i = bisect_right(self.shots, t + 1e-9)
        return max(0.0, self.points[i - 1]) if i else 0.0

    def at(self, t: float) -> float:
        if t >= self.end - 1e-9:
            return self.final
        return self.points_at(t) / (t * self.k) if t > 0 else 0.0

    def smooth(self, t: float) -> float:
        """For something that has to move there, like a needle."""
        n = 9
        return sum(self.at(t - SLOW_S * i / (n - 1)) for i in range(n)) / n

    def rising(self, t: float) -> bool:
        i = bisect_right(self.shots, t + 1e-9)
        return bool(i) and t - self.shots[i - 1] < 0.35 and self.points[i - 1] > (self.points[i - 2] if i > 1 else 0.0)


class Pace(Run):
    """The pace right now: every hit lifts it at once, and it sinks for as long as nothing is hit.

    Each hit is spread out over the time after it, fading by the second. So its average over the
    run is the hit factor, which is also where it settles after the last shot.
    """

    def raw(self, t: float) -> float:
        last = bisect_right(self.shots, t + 1e-9)
        return sum(v * math.exp((q - t) / FADE_S) for q, v in zip(self.shots[:last], self.values)) / FADE_S / self.k

    def smooth(self, t: float) -> float:
        n = 9
        v = max(0.0, sum(self.raw(t - SLOW_S * i / (n - 1)) for i in range(n)) / n)
        a = min(1.0, max(0.0, (t - self.end - 0.15) / LAND_S))
        a = a * a * (3 - 2 * a)
        return v * (1 - a) + self.final * a


def measure(runs: Sequence[Run]) -> float:
    """What good means here: the stage winner if known, otherwise the best of those on screen."""
    won = [float(getattr(r.track.shooter, "stage_best_hf", 0.0) or 0.0) for r in runs]
    return max([w for w in won if w > 0] + [r.final for r in runs] + [0.0])


def scale(runs: Sequence[Run]) -> Tuple[float, float, float]:
    """(top of the scale, step between its figures, what red and green are measured against)."""
    ref = measure(runs) or 1.0
    # The very first shots are divided by next to no time and can go sky high. They may hit the end.
    if any(isinstance(r, Pace) for r in runs):
        # a needle follows every string, and the fastest one should still fit
        need = min(max([ref * 1.3] + [r.smooth(s + SLOW_S) for r in runs for s in r.shots]), ref * 3.0)
    else:
        need = min(max([ref * 1.3] + [r.at(s) for r in runs for s in r.shots[3:]]), ref * 2.0)
    step = next((s for s in (0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0) if need / s <= 8), 100.0)
    half = step / 2
    return math.ceil(need / half - 1e-9) * half, step, ref


def run_of(track, pace: bool = False) -> Optional[Run]:
    r = (Pace if pace else Run)(track)
    return r if r.known else None
