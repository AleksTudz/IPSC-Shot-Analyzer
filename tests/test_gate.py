"""Quiet sounds + gun/hand movement must not become shots.   python tests/test_gate.py

HUD clip: 12 real shots, plus 6 gear noises (holster, mag, hand slap: 15-28 dB quieter than a shot)
made at the same moment as an up-and-down gun movement that looks just like recoil.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_hud_video                                        # noqa: E402
import make_range_video                                      # noqa: E402
from ipsc import detect, learn                               # noqa: E402
from ipsc.media import load_audio                            # noqa: E402

out = Path(__file__).parent / "testdata"
out.mkdir(exist_ok=True)
GEAR = [(2.62, 18), (4.05, 15), (4.55, 22), (6.20, 18), (7.50, 28), (8.10, 16)]
TOL = 0.012


def matched(found, truth):
    return sum(1 for t in truth if any(abs(f - t) < TOL for f in found))


ok = True
for fps in (60, 30):
    p = out / f"hud_gear{fps}.mp4"
    beep, real, fakes = make_hud_video.make(p, fps=fps, seed=11 + fps, gear=GEAR, bobs=[g for g, _ in GEAR])
    a = load_audio(str(p))
    m = detect.gate_margin("hud")
    gear_t = [g for g, _ in GEAR]
    for name, cand in (("rules, default sensitivity", detect.detect_shots(a, beep, None, detect.ShotParams())),
                       ("rules, max sensitivity", detect.detect_shots(a, beep, None, detect.ShotParams(sensitivity=1.0))),
                       ("AI candidate list", learn.candidate_bangs(a, beep, None, 0.07))):
        keep, lv, ref = detect.loudness_gate(a, cand, m)
        kept = [c for c, k in zip(cand, keep) if k]
        before, after = matched(cand, gear_t), matched(kept, gear_t)
        res = detect.recoil_check(str(p), kept, None)
        final = [c for c, k in zip(kept, detect.recoil_accept(res, 0.5)) if k]
        r, g, f = matched(final, real), matched(final, gear_t), matched(final, fakes)
        print(f"  {fps} fps, {name:27s}: gear noises found {before} -> after gate {after}; "
              f"final: {r}/{len(real)} real, {g} gear, {f} other-bay")
        ok &= r == len(real) and g == 0 and f == 0

# the gate must not cost real shots where levels vary more (top-down, shooter moving around)
for seed in (4, 5):
    p = out / f"range_gate{seed}.mp4"
    info = make_range_video.make(p, seed=seed) if "seed" in make_range_video.make.__code__.co_varnames \
        else make_range_video.make(p)
    beep, real = info[0], info[1]
    a = load_audio(str(p))
    cand = learn.candidate_bangs(a, beep, None, 0.07)
    keep, lv, ref = detect.loudness_gate(a, cand, detect.gate_margin("other"))
    kept = [c for c, k in zip(cand, keep) if k]
    print(f"  top-down range clip {seed}: real shots among bangs {matched(cand, real)}/{len(real)}, "
          f"after gate {matched(kept, real)}/{len(real)} (bangs {len(cand)} -> {len(kept)})")
    ok &= matched(kept, real) == matched(cand, real)        # the gate must never drop a real shot
print("OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
