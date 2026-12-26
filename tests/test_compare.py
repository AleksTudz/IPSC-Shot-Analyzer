"""Two shooters compared: the parts add up, stops are paired, and the lead is right along the way."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import compare, review, scoring
from ipsc.compare import Comparison
from ipsc.models import Project, Shooter, Track


def run(stops, shots=(), beep=10.0, name="", **hits):
    """stops: (arrive, leave, x, y) from the beep."""
    s = Shooter(display_name=name, **hits)
    s.score = max(0.0, scoring.ipsc_points(s))
    t = Track(shooter=s, beep_time=beep, trace_size=0.1)
    t.set_shots([beep + q for q in shots])
    t.trace_stops = [(beep + a, beep + b, x, y) for a, b, x, y in stops]
    pts = []
    for (a, b, x, y), nxt in zip(stops, list(stops[1:]) + [None]):
        pts += [(beep + a, x, y), (beep + b, x, y)]
        if nxt:
            for k in range(1, 5):
                f = k / 5
                pts.append((beep + b + f * (nxt[0] - b), x + f * (nxt[2] - x), y + f * (nxt[3] - y)))
    t.trace = t.trace_full = pts
    return t


A = run([(-3, 0.5, .5, .9), (2.2, 5.8, .27, .56), (6.3, 11, .24, .45)], (2.6, 2.8, 3.3, 3.5, 6.9, 7.1, 7.6, 7.8), name="Ann",
        alpha=8)
B = run([(-3, 0.7, .51, .9), (2.5, 8.5, .26, .57), (8.8, 13, .24, .44)], (3.0, 3.3, 4.0, 4.3, 5.1, 9.3, 9.6, 10.2, 10.5), 4.0,
        name="Bo", alpha=6, charlie=2)
c = Comparison(A, B)
assert c.by == "film" and [p.name for p in c.parts] == ["Start", "To position 1", "Position 1", "To position 2", "Position 2"]
assert abs(c.total - (10.5 - 7.8)) < 1e-9 and abs(c.parts[2].gain - 2.4) < 1e-9
assert abs(c.lead(4.0) - 0.3) < 0.03, "unchanged while both are in the place"
assert abs(c.lead(7.5) - 1.7) < 0.03, "grows while the other is still there"
assert abs(c.lead(9.0) - 2.5) < 0.05 and abs(c.lead(50) - 2.7) < 1e-6
assert [c.part_value("shots", 2, i) for i in (0, 1)] == [4, 5]
assert abs(c.part_value("first", 2, 0) - 0.4) < 1e-9 and abs(c.part_value("leave", 2, 0) - 2.3) < 1e-9
assert all(abs(sum(c.times(i).values()) - s.end) < 1e-9 for i, s in enumerate(c.sides))
assert abs(c.best() - sum(min(p.time(0), p.time(1)) for p in c.parts)) < 1e-9 and c.best() <= 7.8 + 1e-9

# the other way round it is the same, with the sign turned
d = Comparison(B, A)
assert abs(d.total + c.total) < 1e-9 and all(abs(d.lead(t / 4) + c.lead(t / 4)) < 0.05 for t in range(60))

# hit factor: time and points are all of it, and so are the rows
w = c.why()
assert abs(w["time"] + w["points"] - w["gain"]) < 1e-9 and abs(sum(w["rows"].values()) - w["time"]) < 1e-9
assert "Ann is 2.70 s faster" in compare.sentence(c), compare.sentence(c)

# a reload is its own thing, in the sums as well
R = run([(-3, 0.5, .5, .9), (2.2, 8, .27, .56)], (2.6, 2.8, 4.6, 4.8, 5.3), alpha=5)
review.set_pause(R, 2, "R")
q = Comparison(R, B)
assert abs(q.times(0)["reload"] - 1.8) < 1e-9
assert compare.whole_value(q, "cmp_reload", 0, 99)[1] == "1.80 s" and compare.whole_value(q, "cmp_reloads", 0, 99)[0] == 1
assert q.part_value("reload", 2, 0) is not None and q.part_value("average", 2, 0) < 0.5

# a run against itself: nothing
same = Comparison(A, A)
assert abs(same.total) < 1e-9 and all(abs(same.lead(t / 10)) < 1e-6 for t in range(120))

# another solution: Bo stops somewhere Ann never does. It counts where it happens, and all adds up
B2 = run([(-3, 0.7, .5, .9), (2.0, 3.0, .7, .7), (4.5, 6.0, .27, .57), (6.5, 7.4, .1, .2), (8.8, 13, .24, .44)],
         (2.2, 2.5, 5.0, 5.3, 7.0, 9.3, 10.0))
c = Comparison(A, B2)
assert [p.only for p in c.parts if p.kind == "move"] == [(0, 1), (0, 1)] and abs(c.total - (10.0 - 7.8)) < 1e-9

# no sound, no shots: compared up to the last arrival both made
c = Comparison(run([(-3, 0.5, .5, .9), (2.2, 5.8, .27, .56), (6.3, 11, .24, .45)]),
               run([(-3, 0.5, .5, .9), (2.3, 8.3, .27, .56), (8.6, 14, .24, .45)]))
assert [p.kind for p in c.parts] == ["start", "move", "place", "move"] and abs(c.total - 2.3) < 1e-9 and c.why() is None

# a shuffle on the spot is not another position
s = run([(-3, 0.5, .5, .9), (2.2, 5.0, .27, .56), (5.05, 6.0, .255, .53), (6.3, 11, .24, .42)])
assert len(compare._stops(s)) == 3

# only shots to go by (head-cams)
e, f = run([], A.rel_shots()), run([], B.rel_shots())
c = Comparison(e, f)
assert c.by == "shots" and abs(c.total - 2.7) < 1e-9 and sum(c.part_value("shots", k, 1) for k, p in enumerate(c.parts)
                                                             if p.kind == "place") == 9
assert compare.of(Project(mode="hud", tracks=[A])) is None and compare.of(Project(mode="sbs", tracks=[e, f])).by == "shots"

rnd = random.Random(3)
for _ in range(150):
    two = []
    for _ in range(2):
        t, stops, shots = rnd.uniform(0, 1), [], []
        stops.append((-2, t, .5, .9))
        for _ in range(rnd.randint(1, 5)):
            a = t + rnd.uniform(.3, 2)
            t = a + rnd.uniform(.7, 4)
            stops.append((a, t, rnd.choice([.2, .4, .6, .8]) + rnd.uniform(-.01, .01), rnd.choice([.2, .5, .8])))
            shots += sorted(rnd.uniform(a, t) for _ in range(rnd.randint(0, 6)))
        two.append(run(stops, shots, alpha=len(shots)))
    q = Comparison(*two)
    if q.parts:
        ends = [s.end for s in q.sides]
        assert abs(q.total - (ends[1] - ends[0])) < 1e-6 and abs(q.lead(99) - q.total) < 1e-6
        assert all(p.time(0) >= 0 and p.time(1) >= 0 for p in q.parts)
        for key in compare.WHOLE:
            compare.whole_value(q, key, 0, 3.0)
        for key in compare.FIELDS:
            for k in range(len(q.parts)):
                q.part_value(key, k, 1, 5.0)
        compare.sentence(q)
print("two shooters compared")
