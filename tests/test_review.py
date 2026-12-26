"""Going through a run: positions, what each shot was, where the time went, and what if."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import hitfactor, review, scoring
from ipsc.models import Project, Shooter, Track
from ipsc.review import Bench, WhatIf
from ipsc.ssi_public import PublicRow, field_hit_factors

REAL = [1.358, 1.986, 2.551, 3.101, 3.64, 5.686, 5.875, 6.443, 6.77, 7.27, 7.693, 8.172, 8.617, 9.064, 11.582, 12.199,
        12.574, 12.992, 13.516, 13.955, 14.587, 14.963, 15.559]


def run(shots=REAL, **hits):
    s = Shooter(**(hits or dict(alpha=17, charlie=4, official_time=15.52)))
    s.score = max(0.0, scoring.ipsc_points(s))
    t = Track(shooter=s, beep_time=10.0)
    t.set_shots([10.0 + x for x in shots])
    return t


# --- positions from the pauses, and by hand
t = run()
assert [(p.first, p.last) for p in review.places(t)] == [(0, 5), (5, 14), (14, 23)]
review.need(t, 0, 5), review.need(t, 1, 8), review.need(t, 2, 8)
assert [review.place_facts(t, p)["extra"] for p in review.places(t)] == [0, 1, 1]
review.split_at(t, 9)
assert [(p.first, p.last, p.needed) for p in review.places(t)] == [(0, 5, 5), (5, 9, 8), (9, 14, 0), (14, 23, 8)]
review.join_at(t, 9)
assert [(p.first, p.last) for p in review.places(t)] == [(0, 5), (5, 14), (14, 23)]
again = Project.from_json(Project(tracks=[t]).to_json()).tracks[0]
assert review.places(again) == review.places(t) and again.place_by_hand

# --- positions from where the shooter stood; a shot on the way goes to the nearest
top = run([1.0, 1.3, 3.0, 5.0, 5.3, 5.9], alpha=6)
top.trace_stops = [(8.0, 12.0, 0.5, 0.9), (14.6, 17.0, 0.3, 0.5)]
assert [(p.first, p.last, round(p.arrive, 1)) for p in review.places(top)] == [(0, 3, -2.0), (3, 6, 4.6)]
assert abs(review.place_facts(top, review.places(top)[1])["first"] - 0.4) < 1e-6

# --- the time is divided without anything left over
for q in (t, top):
    assert abs(sum(review.totals(q).values()) - q.final_time()) < 1e-9
assert review.sorts(t)[0] == "first" and review.sorts(t).count("move") == 2

# --- marks follow a nudged shot, are checked against the result, and can become it
review.mark(t, 3, "C")
review.mark(t, 6, "X")
t.shots[3] += 0.03
assert review.marks(t)[3] == "C" and review.marks(t)[6] == "X"
k = review.filled(t)
assert review.count(k) == {"A": 17, "C": 4, "D": 0, "M": 0, "N": 0, "X": 2} and k[3] == "C" and k[6] == "X"
assert review.differences(t) == {"A": -17, "C": -3}
for i, z in enumerate(k):
    review.mark(t, i, z)
assert review.differences(t) == {}
review.mark(t, 0, "D")
assert review.differences(t) == {"A": -1, "D": 1}
review.use_as_result(t)
assert (t.shooter.alpha, t.shooter.delta, t.shooter.score) == (16, 1, 93.0) and review.differences(t) == {}
review.mark(t, 0, "A")
review.use_as_result(t)
assert t.shooter.score == 97.0

# --- the gauge uses what was marked
r = hitfactor.Run(t)
assert r.values[3] == 3.0 and r.values[6] == 0.0 and abs(r.at(r.end) - t.hit_factor()) < 1e-9

# --- what if: the real run is the real run, and known changes give known answers
b = Bench(t)
assert b.real()[0] == 97 and abs(b.real()[2] - 97 / 15.52) < 1e-9 and not b.guessed
assert abs(b.run(WhatIf(kinds=["A" if z == "C" else z for z in b.kinds]))[2] - 105 / 15.52) < 1e-9
p, s, _ = b.run(WhatIf(never=[6]))
assert p == 97 and abs(s - (15.52 - 0.189)) < 1e-6
p, s, _ = b.run(WhatIf(first_s=0.2, move_s=0.3, no_shoot=1, procedurals=1))
assert p == 77 and abs(s - (15.52 - 0.8)) < 1e-6
names = [n for n, _, _ in b.ideas()]
assert names[0] == "Alpha instead of all 4 charlies" and "Without the 2 extra shots" in names
assert abs(b.worth()["C"] - 2 / b.real()[2]) < 1e-9
t.shooter.stage_field, t.shooter.stage_best_hf = [8.0, 6.5, 6.3, 5.0], 8.0
assert b.standing(6.25)[1:] == (4, 5) and b.standing(6.4)[1:] == (3, 5) and b.standing(9.0) == (100.0, 1, 5)
rows = [PublicRow(first_name=a, last_name="X", division=d, hit_factor=h) for a, d, h in
        (("A", "Optics", 7.0), ("B", "Optics", 9.5), ("C", "Open", 12.0), ("D", "Optics", 3.0))]
assert field_hit_factors(rows, rows[0]) == [9.5, 3.0]

# --- never breaks, whatever is entered
rnd = random.Random(1)
for _ in range(300):
    n = rnd.randint(1, 30)
    x, at = [], 0.0
    for _ in range(n):
        at += rnd.choice([0.2, 0.25, 0.5, 0.9, 2.5])
        x.append(at)
    q = run(x, alpha=rnd.randint(0, 25), charlie=rnd.randint(0, 6), delta=rnd.randint(0, 3), mike=rnd.randint(0, 3),
            no_shoot=rnd.randint(0, 2), procedurals=rnd.randint(0, 1), power_factor=rnd.choice(["Major", "Minor"]))
    for i in rnd.sample(range(n), rnd.randint(0, n)):
        review.mark(q, i, rnd.choice(list(review.KINDS)))
    b = Bench(q)
    assert abs(b.real()[2] - q.hit_factor()) < 1e-9
    assert all(b.run(w)[2] >= b.real()[2] for _, w, _ in b.ideas())
    b.run(WhatIf(never=list(range(n)), split_pct=50, move_s=9))
    rr = hitfactor.Run(q)
    assert abs(sum(rr.values) - max(0, q.shooter.score)) < 1e-6 and abs(rr.at(rr.end) - q.hit_factor()) < 1e-9
print("a run, gone through")
