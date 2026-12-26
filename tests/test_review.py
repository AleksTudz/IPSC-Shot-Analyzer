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

# --- reloads: suggested, said, timed, and out of the splits and transitions
q = run([1.5, 1.8, 2.4, 2.65, 3.2, 3.45, 5.3, 5.55, 6.1, 6.35, 8.9, 9.15], alpha=12)
assert review.maybe_reloads(q) == [6, 10]
q.rounds_in_gun = 10
assert review.maybe_reloads(q) == [10], "one is enough, and the longest pause is the one"
q.rounds_in_gun = 5
assert review.maybe_reloads(q) == [], "no pause where it would have to be"
q.rounds_in_gun = 0
was = review.totals(q)
review.set_pause(q, 6, "R")
assert review.maybe_reloads(q) == [10] and review.sorts(q)[6] == ("move" if 6 in {p.first for p in review.places(q)} else "reload")
q.place_by_hand, q.place_starts = True, [q.shots[10]]
assert review.sorts(q)[6] == "reload" and abs(review.totals(q)["reload"] - 1.85) < 1e-9
assert abs(sum(review.totals(q).values()) - q.final_time()) < 1e-9 and max(review.inner(q)) < 0.7
review.set_pause(q, 10, "R")
assert [(r["shot"], r["moving"]) for r in review.reloads(q)] == [(6, False), (10, True)] and review.sorts(q)[10] == "move"
b = Bench(q)
assert abs(b.run(WhatIf(reload_s=0.3))[1] - (q.result_time() - 0.3)) < 1e-9, "only the one standing still"
assert "0.3 s faster reload" in [n for n, _, _ in b.ideas()]
review.set_pause(q, 6, "J")
b = Bench(q)
assert review.totals(q)["reload"] == 0 and b.run(WhatIf(no_jam=True))[1] < q.result_time() - 1
review.set_pause(q, 6, "-")
assert review.maybe_reloads(q) == [] and review.sorts(q)[6] == "transition"
again = Project.from_json(Project(tracks=[q]).to_json()).tracks[0]
assert review.pauses(again) == {6: "-", 10: "R"}

# --- what the user says goes before how long it was
def long_run():
    return run([1.5, 1.8, 2.4, 2.65, 3.2, 3.45, 5.3, 5.55, 6.1, 6.35, 8.9, 9.15], alpha=12)


q = long_run()
assert review.sorts(q)[1:6] == ["split", "transition", "split", "transition", "split"] and review.sorts(q)[6] == "move"
review.set_pause(q, 2, "S"), review.set_pause(q, 3, "T")
assert review.sorts(q)[1:6] == ["split", "split", "transition", "transition", "split"]
f = review.place_facts(q, review.places(q)[0])
assert abs(f["split"] - (0.3 + 0.6 + 0.25) / 3) < 1e-9 and abs(f["transition"] - (0.25 + 0.55) / 2) < 1e-9
assert abs(sum(review.totals(q).values()) - q.final_time()) < 1e-9
# a slow transition isn't a new position, nor a reload, and taking the mark away brings it all back
before = [(p.first, p.last) for p in review.places(q)]
review.set_pause(q, 6, "T")
assert [p.first for p in review.places(q)] == [0, 10] and review.sorts(q)[6] == "transition" and 6 not in review.maybe_reloads(q)
review.set_pause(q, 6, "")
assert [(p.first, p.last) for p in review.places(q)] == before and not q.place_by_hand
# with shots needed entered, or positions made by hand, the two are joined and the numbers go along
review.need(q, 0, 6), review.need(q, 1, 4), review.need(q, 2, 2)
review.set_pause(q, 6, "S")
assert [(p.first, p.needed) for p in review.places(q)] == [(0, 10), (10, 2)]
review.split_at(q, 6)
assert [p.first for p in review.places(q)] == [0, 6, 10] and 6 not in review.pauses(q), "a position starts there after all"
# from the film as well: the stop lasts until they leave the second one
q = long_run()
q.trace_stops = [(10.0, 13.8), (15.0, 16.6), (18.6, 20.0)]
assert [p.first for p in review.places(q)] == [0, 6, 10]
review.set_pause(q, 6, "T")
assert [(p.first, round(p.arrive, 3), round(p.leave, 3)) for p in review.places(q)] == [(0, 0.0, 6.6), (10, 8.6, 10.0)]
assert review.pauses(Project.from_json(Project(tracks=[q]).to_json()).tracks[0]) == {6: "T"}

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
        review.set_pause(q, i, rnd.choice(list(review.PAUSES)))
    q.rounds_in_gun = rnd.choice([0, 5, 15])
    review.maybe_reloads(q)
    b = Bench(q)
    assert abs(b.real()[2] - q.hit_factor()) < 1e-9
    assert all(b.run(w)[2] >= b.real()[2] for _, w, _ in b.ideas())
    b.run(WhatIf(never=list(range(n)), split_pct=50, move_s=9))
    rr = hitfactor.Run(q)
    assert abs(sum(rr.values) - max(0, q.shooter.score)) < 1e-6 and abs(rr.at(rr.end) - q.hit_factor()) < 1e-9
print("a run, gone through")
