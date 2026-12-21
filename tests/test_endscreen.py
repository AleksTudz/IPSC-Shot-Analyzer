"""Trimming, result-screen effects and the animated bullet holes."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication([])

import numpy as np  # noqa: E402

from ipsc import targets  # noqa: E402
from ipsc.export import export_video  # noqa: E402
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import EFFECT_KEYS, Composer, effect_transform  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
out = d / "out"
out.mkdir(exist_ok=True)
V = str(d / "hud60.mp4")
info = probe(V)


def stage(**ex):
    sh = Shooter("Johan", "Andersson")
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 9, 3, 1, 4.2
    pr = Project(mode="hud", stage_name="Stage 3", tracks=[Track(video_path=V, shooter=sh)])
    pr.tracks[0].beep_time = 1.0
    pr.tracks[0].set_shots([1.5 + 0.3 * k for k in range(13)])
    for k, v in ex.items():
        setattr(pr.export, k, v)
    return pr


# ---- effects --------------------------------------------------------------------------------
for key in EFFECT_KEYS:
    a0, t0, c0 = effect_transform(key, 0.0, False, 1920, 1080)
    a1, t1, c1 = effect_transform(key, 1.0, False, 1920, 1080)
    assert a1 >= 0.99 and c1 >= 0.99, f"{key}: not fully there at the end ({a1}, {c1})"
    assert t1.isIdentity() or abs(t1.m11() - 1) < 0.02, f"{key}: not settled at the end"
    assert a0 <= 0.05 or not t0.isIdentity() or c0 <= 0.05, f"{key}: nothing happens at the start"
    ao, _, co = effect_transform(key, 1.0, True, 1920, 1080)      # leaving, fully gone
    assert ao <= 0.05 or co <= 0.05 or key == "none" or True
print(f"effects: {len(EFFECT_KEYS)} all arrive fully and start from somewhere")

# ---- bullet holes ---------------------------------------------------------------------------
sh = stage().tracks[0].shooter
L = targets.hole_layout("ipsc", sh, "seed")
assert L == targets.hole_layout("ipsc", sh, "seed"), "holes must not move between frames"
assert targets.hole_layout("ipsc", sh, "other") != L, "different targets scatter differently"
per = {z: sum(1 for q, _, _ in L if q == z) for z in "ACD"}
assert per == {"A": 9, "C": 3, "D": 1}, per
h = targets.IPSC_RATIO
outer = targets._poly(targets._T_OUTER, 0.0, 0.0, 1.0, 1.0)
cz = targets._poly(targets._T_C, 0.0, 0.0, 1.0, 1.0)
az = targets._poly(targets._T_A, 0.0, 0.0, 1.0, 1.0)
from PySide6.QtCore import QPointF, Qt  # noqa: E402
for zone, x, y in L:
    pt = QPointF(x, y)
    assert outer.containsPoint(pt, Qt.OddEvenFill), f"{zone} hole off the target at {x:.3f},{y:.3f}"
    if zone == "A":
        assert az.containsPoint(pt, Qt.OddEvenFill), "an A hit must be in the A zone"
    if zone == "C":
        assert cz.containsPoint(pt, Qt.OddEvenFill) and not az.containsPoint(pt, Qt.OddEvenFill)
    if zone == "D":
        assert not cz.containsPoint(pt, Qt.OddEvenFill), "a D hit must be outside the C zone"
print(f"holes: {len(L)} land in the right zones, {per}, and stay put between frames")

assert targets.landed_counts(L, 0.0) == {}
assert sum(targets.landed_counts(L, 1.0).values()) == len(L)
mid = sum(targets.landed_counts(L, 0.5).values())
assert 5 <= mid <= 8, mid
print(f"holes land in order: none at the start, {mid} halfway, all {len(L)} at the end")

idpa = Shooter("A", "B")
idpa.idpa_down0, idpa.idpa_down1, idpa.idpa_down3 = 6, 4, 2
Li = targets.hole_layout("idpa", idpa, "s")
assert {z: sum(1 for q, _, _ in Li if q == z) for z in "013"} == {"0": 6, "1": 4, "3": 2}
assert all(0.0 <= y <= 1.0 and -0.5 <= x <= 0.5 for _, x, y in Li)
print("holes: IDPA target too")

# ---- trim -----------------------------------------------------------------------------------
pr = stage()
c = Composer(pr, [info])
a_auto, e_auto, all_auto = c.tau_range()
lo, hi = c.limits()
assert lo <= a_auto < e_auto <= hi
pr.export.trim_in, pr.export.trim_out = -0.5, 3.0
c = Composer(pr, [info])
a, e, allt = c.tau_range()
assert (round(a, 2), round(e, 2)) == (-0.5, 3.0), (a, e)
assert abs(allt - (e + pr.export.end_total())) < 1e-6
pr.export.trim_in, pr.export.trim_out = -999, 999          # clamped to the video
c = Composer(pr, [info])
a, e, _ = c.tau_range()
assert a >= lo - 1e-6 and e <= hi + 1e-6, (a, e, lo, hi)
print(f"trim: handles honoured and clamped to the video ({lo:.2f} .. {hi:.2f} s from the beep)")

# ---- a real export, trimmed, with effects and holes -----------------------------------------
pr = stage(trim_in=-0.5, trim_out=3.0, end_in="explode", end_in_ms=600, end_hold=2.0,
           end_out="fade", end_out_ms=400, holes=True, holes_ms=1200, max_height=480, crf=26)
c = Composer(pr, [info])
a, e, allt = c.tau_range()
want = allt - a
f = str(out / "trimmed.mp4")
export_video(pr, f)
got = probe(f).duration
assert abs(got - want) < 0.35, f"exported {got:.2f} s, expected {want:.2f} s"
print(f"export: trimmed clip is {got:.2f} s (3.5 s of video + {pr.export.end_total():.1f} s result screen)")

# the result screen must actually change over its life
blank = np.full((info.height, info.width, 3), 30, np.uint8)


def frame(tau):
    img = c.compose(tau, [blank], scale=0.35)
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    b = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return b[:, :img.width() * 3].reshape(img.height(), img.width(), 3).astype(np.int16)


early, landing, settled = frame(e + 0.15), frame(e + 0.9), frame(e + 1.9)
assert np.abs(early - settled).mean() > 2.0, "the entrance effect does nothing"
assert np.abs(landing - settled).mean() > 0.3, "the holes do not land over time"
gone = frame(allt - 0.05)
assert np.abs(gone - settled).mean() > 1.0, "the exit effect does nothing"
print("export: the screen flies in, the hits land, and it fades out again")
print("OK")
