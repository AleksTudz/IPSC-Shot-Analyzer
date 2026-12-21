"""HUD recoil check: real shots (gun flips up and returns) are kept, equally loud bangs from
other bays (gun still or swinging sideways) are rejected. Runs on 60/30 fps and weak recoil."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ipsc import detect  # noqa: E402
from ipsc.media import load_audio  # noqa: E402
import make_hud_video  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
d.mkdir(exist_ok=True)
cases = [("hud60", dict(fps=60, seed=3)), ("hud30", dict(fps=30, seed=5)),
         ("hud60weak", dict(fps=60, seed=7, recoil_px=35)), ("hud30weak", dict(fps=30, seed=9, recoil_px=35))]
for name, kw in cases:
    p = d / f"{name}.mp4"
    beep, real, fakes = make_hud_video.make(p, **kw)
    a = load_audio(str(p))
    b = detect.detect_beep(a).time
    cand = detect.detect_shots(a, b)
    assert len(cand) == len(real) + len(fakes), (name, len(cand))
    ok = detect.recoil_accept(detect.recoil_check(str(p), cand))
    kept = [c for c, k in zip(cand, ok) if k]
    real_kept = sum(1 for c in kept if min(abs(c - r) for r in real) < 0.01)
    fake_kept = len(kept) - real_kept
    print(f"{name}: {len(cand)} loud bangs -> kept {real_kept}/{len(real)} real shots, {fake_kept}/{len(fakes)} fakes")
    assert real_kept == len(real) and fake_kept == 0
print("OK")
