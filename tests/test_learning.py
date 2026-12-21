"""The learned model: train on corrected stages, then judge new stages it has never seen.

Range recordings (top-down mode): own shots vs louder neighbouring bays and steel pings.
HUD recordings: real shots with recoil vs equally loud bangs while the gun is still / swinging.
"""
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ipsc import detect, learn  # noqa: E402
from ipsc.media import load_audio  # noqa: E402
import make_hud_video  # noqa: E402
import make_range_video  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
d.mkdir(exist_ok=True)


def score(found, truth, tol=0.012):
    hit = sum(1 for s in truth if any(abs(s - f) <= tol for f in found))
    extra = sum(1 for f in found if not any(abs(s - f) <= tol for s in truth))
    return hit, extra


def run(fam, clips_train, clips_test, maker):
    brain = learn.Brain(Path(tempfile.mkdtemp()) / "brain.json")
    for name, kw in clips_train:
        p = d / f"{name}.mp4"
        beep, shots, *_ = maker(p, **kw)
        a = load_audio(str(p))
        b = detect.detect_beep(a).time
        cand = learn.candidate_bangs(a, b, None, 0.07)
        times, y = learn.label_stage(cand, shots)            # = the user's corrected shot list
        X = learn.stage_features(fam, a, str(p), times, b)
        brain.add_stage(fam, learn.Brain.stage_key(str(p), b), X, y)
    print(" ", brain.status(fam))
    m = brain.model(fam)
    assert m is not None
    for name, kw in clips_test:
        p = d / f"{name}.mp4"
        beep, shots, *_ = maker(p, **kw)
        a = load_audio(str(p))
        b = detect.detect_beep(a).time
        rule = detect.detect_shots(a, b)
        if fam == "hud":
            rule = [c for c, ok in zip(rule, detect.recoil_accept(detect.recoil_check(str(p), rule))) if ok]
        cand = learn.candidate_bangs(a, b, None, 0.07)
        X = learn.stage_features(fam, a, str(p), cand, b)
        ai = [c for c, pr in zip(cand, m.prob(X)) if pr >= 0.5]
        rh, rx = score(rule, shots)
        ah, ax = score(ai, shots)
        print(f"  {name}: {len(shots)} real shots | rules: {rh} found, {rx} false | AI: {ah} found, {ax} false")
        yield len(shots), ah, ax


print("Top-down / range recordings:")
res = list(run("other", [("range1", dict(seed=1)), ("range2", dict(seed=2)), ("range3", dict(seed=3))],
               [("range4", dict(seed=4)), ("range5", dict(seed=5))], make_range_video.make))
for n, hit, extra in res:
    assert hit >= n - 1 and extra <= 1, (n, hit, extra)

print("HUD recordings:")
res = list(run("hud", [("hudA", dict(fps=60, seed=11)), ("hudB", dict(fps=30, seed=12, recoil_px=45))],
               [("hudC", dict(fps=60, seed=13, recoil_px=40)), ("hudD", dict(fps=30, seed=14))],
               lambda p, **kw: make_hud_video.make(p, **kw)))
for n, hit, extra in res:
    assert hit == n and extra == 0, (n, hit, extra)
print("OK")
