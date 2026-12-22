"""DMR (SDSSF 2024 ed. 1.1): a point a hit, less no-shoots and excess rounds, plus a time factor."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import scoring
from ipsc.models import Project, Shooter, Track

assert "DMR" in scoring.SPORTS
assert not scoring.is_hit_factor("DMR"), "DMR does not use a hit factor"
assert scoring.is_points("DMR"), "DMR is scored on points, highest wins"
divs = scoring.DIVISIONS["DMR"]
for d in ("SA Open", "Bolt Open", "5.56 SA", "5.56 SA LPVO", "7.62 SA", "Magnum Bolt"):
    assert d in divs, f"{d} missing from the DMR divisions"
assert any(d.startswith("SR ") for d in divs), "Service Rifle (MIL/LEO) must be selectable"


def track(hits=20, ns=0, excess=0, time=18.0, all_hit=True):
    sh = Shooter("Johan", "Andersson")
    sh.dmr_hits, sh.dmr_no_shoots, sh.dmr_excess, sh.dmr_all_hit = hits, ns, excess, all_hit
    sh.official_time = time
    t = Track(video_path="x", shooter=sh)
    t.beep_time = 0.0
    t.set_shots([0.8 + 0.5 * k for k in range(max(1, hits))])
    return t


# --- hit points -----------------------------------------------------------
assert scoring.dmr_hit_points(track(20).shooter) == 20, "a point a hit"
assert scoring.dmr_hit_points(track(20, ns=2).shooter) == 18, "a no-shoot impact costs a point"
assert scoring.dmr_hit_points(track(20, excess=3).shooter) == 17, "each round over the limit costs a point"
assert scoring.dmr_hit_points(track(20, ns=1, excess=1).shooter) == 18

# --- the time factor ------------------------------------------------------
t = track(20, time=18.0)
assert abs(scoring.dmr_time_points(t, 30.0, 1.0) - 12.0) < 1e-9, "12 s left at factor 1.0 is 12 points"
assert abs(scoring.dmr_time_points(t, 30.0, 0.5) - 6.0) < 1e-9, "the factor scales it"
assert scoring.dmr_time_points(t, 0.0, 1.0) == 0.0, "no limit set, no time factor"
assert scoring.dmr_time_points(track(20, time=31.0), 30.0, 1.0) == 0.0, "over the limit, nothing"
assert scoring.dmr_time_points(track(20, all_hit=False), 30.0, 1.0) == 0.0, \
    "the factor is only for a stage where every target was hit"
assert scoring.dmr_time_points(track(20, excess=1), 30.0, 1.0) == 0.0, \
    "going over the round limit forfeits the time factor too (9.4.6)"

# --- the stage score ------------------------------------------------------
assert abs(scoring.dmr_score(track(20, time=18.0), 30.0, 1.0) - 32.0) < 1e-9
assert abs(scoring.dmr_score(track(20, ns=2, time=18.0), 30.0, 1.0) - 30.0) < 1e-9
assert abs(scoring.dmr_score(track(20, all_hit=False, time=18.0), 30.0, 1.0) - 20.0) < 1e-9
assert abs(scoring.final_score(track(20, time=18.0), "DMR", 30.0, 1.0) - 32.0) < 1e-9
assert scoring.better(32.0, 30.0, "DMR"), "more points is better"
assert not scoring.better(30.0, 32.0, "DMR")

# the rulebook recommends the time factor stays under about a fifth of the score
s_hits = scoring.dmr_hit_points(track(21).shooter)
s_time = scoring.dmr_time_points(track(21, time=25.0), 30.0, 0.8)
assert s_time / (s_hits + s_time) < 0.20, "a 0.8 factor on 5 s left should be a modest share"

# --- a real published stage, scored row by row ----------------------------
# "1. 200m Speed", par time 20.00 s. These are the scores the match actually gave, and they only
# come out if the par-time points are rounded to a tenth: unrounded, row 1 would read 8.24.
REAL = [(8, 15.15, "5.56 SA LPVO", 8.20), (8, 18.25, "SA Open", 8.10),
        (8, 18.65, "SA Open", 8.10), (8, 19.95, "SA Open", 8.00),
        (7, 20.00, "Bolt Open", 7.00), (5, 20.00, "SA Open", 5.00),
        (2, 20.00, "SA Open", 2.00)]
for hits, tm, div, want in REAL:
    sh = Shooter("A", "B")
    sh.dmr_hits, sh.dmr_all_hit, sh.official_time = hits, True, tm
    tr = Track(video_path="x", shooter=sh)
    tr.beep_time = 0.0
    tr.set_shots([0.5 + 0.2 * k for k in range(max(1, hits))])
    got = scoring.dmr_score(tr, 20.0, 0.05)
    assert abs(got - want) < 1e-9, f"{hits} hits in {tm}s should score {want}, got {got}"
    assert div in scoring.DIVISIONS["DMR"], f"the division {div!r} must be offered"
assert abs(scoring.dmr_time_points(track(8, time=15.15), 20.0, 0.05) - 0.2) < 1e-9, \
    "4.85 s left at 0.05 is 0.2425, which the match rounded to 0.2"

# semi-auto and bolt are separate divisions throughout, never one "Open"
divs = scoring.DIVISIONS["DMR"]
assert "SA Open" in divs and "Bolt Open" in divs and "Open" not in divs
assert "22LR SA" in divs and "22LR Bolt" in divs
assert sum(1 for d in divs if d.startswith("SR ")) == 5, "five Service Rifle divisions"

# --- deductions come off the points ---------------------------------------
d = track(8, time=15.15)
d.shooter.dmr_deductions = 1.5
assert abs(scoring.dmr_hit_points(d.shooter) - 6.5) < 1e-9
assert abs(scoring.dmr_score(d, 20.0, 0.05) - 6.7) < 1e-9, "deductions apply before the par-time points"

# --- metrics reach the result screen --------------------------------------
from ipsc.overlay import AUTO_ROWS, AUTO_STATS, HudState, auto_key
assert auto_key("DMR") == "dmr" and auto_key("IPSC") == "hf" and auto_key("IDPA") == "idpa"
assert "dmr_final" in AUTO_STATS["dmr"] and "dmr_time_bonus" in AUTO_ROWS["dmr"]
tr = track(20, time=18.0)
c = scoring.Ctx(tr, HudState(tr, 1e9), "DMR", "S1", 0, 30.0, 1.0)
assert scoring.value("dmr_final", c) == "32.00"
assert scoring.value("dmr_points", c) == "20"
assert scoring.label("dmr_time_bonus") == "PAR-TIME POINTS", "call it what the results call it"
assert scoring.label("dmr_limit") == "PAR TIME"
assert scoring.value("dmr_time_bonus", c) == "+12.00"
assert scoring.value("dmr_left", c) == "12.00"
assert scoring.value("dmr_limit", c) == "30"
# DMR metrics must not leak into the other sports' pickers
assert "dmr_final" not in {m.key for m in scoring.metrics_for("IPSC")}
assert "hit_factor" not in {m.key for m in scoring.metrics_for("DMR")}

# --- it survives a save and load -----------------------------------------
pr = Project(sport="DMR", dmr_time_limit=30.0, dmr_time_factor=0.8, tracks=[track(20)])
back = Project.from_json(pr.to_json())
assert back.sport == "DMR" and back.dmr_time_limit == 30.0 and back.dmr_time_factor == 0.8
assert back.tracks[0].shooter.dmr_hits == 20
assert Project().dmr_time_factor == 0.05, "a factor that matches real matches, not a placeholder 1.0"
assert Project().dmr_time_limit == 0.0, "no par time until one is entered"
print("OK")

# --- competitor categories -------------------------------------------------
# "SS" in the Cat column of a DMR result sheet is Super Senior.
assert "Super Senior" in scoring.CATEGORIES["DMR"]
assert scoring.cat_short("Super Senior") == "SS"
assert scoring.cat_short("Lady") == "L" and scoring.cat_short("Junior") == "J"
assert scoring.cat_short("") == "" and scoring.cat_short("Something else") == "Something else", \
    "an unknown category is printed as written rather than dropped"
# IDPA uses SS for Sharpshooter, a classification - the two must not be confused
assert "SS" in scoring.CLASSES["IDPA"] and "SS" not in scoring.CATEGORIES["IDPA"]
assert scoring.CLASSES["DMR"] == [""], "the rulebook defines no DMR classes; the field stays open"

sh2 = Shooter("A", "B")
assert sh2.category == "", "nobody is in a category unless entered in one"
sh2.category = "Super Senior"
t2 = Track(video_path="x", shooter=sh2)
t2.beep_time = 0.0
t2.set_shots([1.0])
c2 = scoring.Ctx(t2, __import__("ipsc.overlay", fromlist=["HudState"]).HudState(t2, 1e9), "DMR", "", 0)
assert scoring.value("category", c2) == "SS", "the result screen prints the short form"
assert scoring.value("category", scoring.Ctx(
    track(8), __import__("ipsc.overlay", fromlist=["HudState"]).HudState(track(8), 1e9), "DMR", "", 0)) == "-"

from ipsc.models import Project as _P
pr2 = _P(sport="DMR", tracks=[t2])
assert _P.from_json(pr2.to_json()).tracks[0].shooter.category == "Super Senior", "it must survive a save"
print("OK (categories)")
