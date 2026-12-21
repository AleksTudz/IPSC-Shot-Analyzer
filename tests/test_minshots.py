"""The stage minimum, and what the result screen says about make-up shots."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import scoring
from ipsc.overlay import Style, HudState, draw_end_screen
from ipsc.models import Project, Track, Shooter
from ipsc.theme import default_theme


def track(fired):
    sh = Shooter("Johan", "Andersson")
    sh.alpha, sh.charlie, sh.delta, sh.mike = 7, 5, 1, 0
    sh.rounds_fired, sh.official_time = fired, 10.52
    t = Track(video_path="x", shooter=sh)
    t.beep_time = 0.0
    t.set_shots([0.8 + 0.25 * k for k in range(fired)])
    return t


def ctx(fired, low):
    t = track(fired)
    return scoring.Ctx(t, HudState(t, 1e9), "IPSC", "S4", low)


# --- the arithmetic -------------------------------------------------------
assert scoring.makeups(ctx(15, 12)) == (15, 12, 3), "three over the minimum is three make-ups"
assert scoring.makeups(ctx(12, 12)) == (12, 12, 0), "exactly the minimum"
assert scoring.makeups(ctx(10, 12)) == (10, 12, -2), "under the minimum"
assert scoring.makeups(ctx(15, 0)) is None, "no minimum entered means no verdict"
assert scoring.value("shots_of_min", ctx(15, 12)) == "15 / 12"
assert scoring.value("shots_of_min", ctx(15, 0)) == "15", "falls back to the bare count"
assert scoring.value("makeups", ctx(15, 12)) == "+3"
assert scoring.value("makeups", ctx(12, 12)) == "NONE"
assert scoring.value("makeups", ctx(15, 0)) == "-"

# The FIRED count is the shooter's own statement when they have made one. Detection still misses
# shots: entering 32 and reading 28 back is wrong whatever the detector found.
t = track(32)
t.set_shots([0.8 + 0.25 * k for k in range(28)])      # detector only found 28 of the 32
c = scoring.Ctx(t, HudState(t, 1e9), "IPSC", "", 28)
assert scoring.fired_count(c) == 32, "32 entered must read 32, not the 28 detected"
assert scoring.value("shots_fired", c) == "32"
assert scoring.value("shots_of_min", c) == "32 / 28"
assert scoring.makeups(c) == (32, 28, 4), "32 fired against a 28 minimum is four make-ups"
t.shooter.rounds_fired = 0                             # nothing entered: fall back to the timeline
c = scoring.Ctx(t, HudState(t, 1e9), "IPSC", "", 28)
assert scoring.fired_count(c) == 28 and scoring.makeups(c) == (28, 28, 0)

# --- the minimum changes nothing but the caption -------------------------
t = track(15)
plain = scoring.Ctx(t, HudState(t, 1e9), "IPSC", "S4", 0)
withmin = scoring.Ctx(t, HudState(t, 1e9), "IPSC", "S4", 12)
for key in ("shots_fired", "official_time", "hit_factor", "points", "first_shot", "fastest_split",
            "average_split", "longest_split", "hits"):
    assert scoring.value(key, plain) == scoring.value(key, withmin), f"{key} must not move with a minimum set"
# the minimum must not reach the count either, however far apart the two are
odd = track(32)
odd.set_shots([0.8 + 0.25 * k for k in range(28)])
for low in (0, 1, 28, 99):
    assert scoring.fired_count(scoring.Ctx(odd, HudState(odd, 1e9), "IPSC", "", low)) == 32
assert scoring.final_score(t, "IPSC") == scoring.final_score(track(15), "IPSC")
assert t.hit_factor() == track(15).hit_factor(), "the minimum is not part of scoring"
assert t.result_time() == track(15).result_time(), "the minimum is not part of timing"

# --- it reaches the result screen ----------------------------------------
sty = Style(default_theme(), {})
W, H = 1280, 720


def render(low, fired):
    img = QImage(W, H, QImage.Format.Format_RGB888)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    draw_end_screen(p, sty, W, H, [track(fired)], "IPSC", "STAGE 4", 1.0, "none", min_shots=low)
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(H, img.bytesPerLine())[:, :W * 3]
    return a.reshape(H, W, 3).copy()      # a view dies with the QImage


def changed(a, b):
    return int((np.abs(a.astype(int) - b.astype(int)) > 12).sum())


none, on, over, short = render(0, 15), render(12, 12), render(12, 15), render(12, 10)
assert changed(none, over) > 500, "the minimum must visibly change the shot counter"
assert changed(on, over) > 300, "on count and make-ups must not look the same"
assert changed(on, short) > 300, "short of the minimum must not look like on count"
assert changed(none, render(0, 15)) == 0, "same inputs must render identically"

# --- the fourth stat box is shots, not hits ------------------------------
from ipsc.overlay import AUTO_STATS
assert "shots_of_min" in AUTO_STATS["hf"], "the result screen must carry shots against the requirement"
assert "hits" not in AUTO_STATS["hf"], "the A/C/D/M chips under the target already say what the hits were"

# the box shows the fired count whatever the detector found, and the requirement beside it
t = track(32)
t.set_shots([0.9 + 0.6 * k for k in range(28)])
c = scoring.Ctx(t, HudState(t, 1e9), "IPSC", "S4", 28)
assert scoring.value("shots_of_min", c) == "32 / 28"
assert scoring.value("shots_of_min", scoring.Ctx(t, HudState(t, 1e9), "IPSC", "S4", 0)) == "32"

# --- it survives a save and load -----------------------------------------
pr = Project(min_shots=12, stage_name="S4")
assert Project.from_json(pr.to_json()).min_shots == 12
assert Project.from_json('{"tracks": []}').min_shots == 0, "older projects default to no minimum"
print("OK")
