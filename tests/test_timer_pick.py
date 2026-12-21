"""Timer-guided pick: official time + rounds fired.   python tests/test_timer_pick.py
Top-down range clips where neighbouring bays are about as loud as the shooter."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_range_video                       # noqa: E402
from ipsc import detect                       # noqa: E402
from ipsc.media import load_audio             # noqa: E402

out = Path(__file__).parent / "testdata"
out.mkdir(exist_ok=True)
ok = True
for seed in (4, 5, 6):
    p = out / f"timer{seed}.mp4"
    beep, real, fakes = make_range_video.make(p, seed=seed)
    a = load_audio(str(p))
    b = detect.detect_beep(a).time
    official = real[-1] - beep + 0.01                 # what the shot timer shows
    shots, rest = detect.pick_by_timer(a, b, official, len(real))
    right = sum(any(abs(s - r) < 0.015 for s in shots) for r in real)
    after = sum(1 for f in fakes if f > real[-1] + 0.05)
    in_review = sum(any(abs(x - r) < 0.015 for x in rest) for r in real)
    print(f"  clip {seed}: {right}/{len(real)} correct; neighbour bangs after the last shot: {after} "
          f"(all ignored); missed real shots offered for review: {in_review}/{len(real) - right}")
    ok &= right >= len(real) - 2 and right + in_review >= len(real) - 1
    ok &= all(s <= b + official + 0.08 for s in shots)
print("OK" if ok else "FAILED")
sys.exit(0 if ok else 1)
