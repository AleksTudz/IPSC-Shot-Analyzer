"""No impossible splits: a shot's echo isn't a second shot.  python tests/test_splits.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import detect                      # noqa: E402
from ipsc.media import AUDIO_SR as SR        # noqa: E402

rng = np.random.default_rng(2)
a = rng.normal(0, 0.004, 12 * SR).astype(np.float32)


def bang(t, amp, tau=0.010, L=0.10):
    i = int(t * SR)
    n = int(L * SR)
    a[i:i + n] += (rng.normal(0, 1, n) * np.exp(-np.arange(n) / (tau * SR)) * amp).astype(np.float32)


beep = 1.0
shots = [2.00, 2.25, 2.37, 3.40, 3.60, 4.80, 4.93, 6.00]     # includes fast 0.12 / 0.13 s splits
for s in shots:
    bang(s, 0.7)
    bang(s + 0.07, 0.35, tau=0.02)          # echo 70 ms later (quieter, as on real footage)
bang(5.50, 0.05)                            # a weak click ...
bang(5.53, 0.6)                             # ... 30 ms before a shot -> the shot is the strong one
shots_all = sorted(shots + [5.53])

for name, found in (("rules", detect.detect_shots(a, beep, None, detect.ShotParams())),
                    ("rules, max sensitivity", detect.detect_shots(a, beep, None, detect.ShotParams(sensitivity=1.0)))):
    kept, dropped = detect.enforce_min_split(a, found, 0.10)
    splits = np.diff(kept)
    hit = sum(any(abs(k - s) < 0.006 for k in kept) for s in shots_all)
    print(f"  {name:24s}: {len(found)} bangs -> {len(kept)} shots, {hit}/{len(shots_all)} at the shot (not the echo), "
          f"shortest split {splits.min():.3f} s")
    assert hit == len(shots_all) and len(kept) == len(shots_all) and splits.min() >= 0.10

ev = detect.group_echoes(a, detect.detect_shots(a, beep, None, detect.ShotParams(sensitivity=1.0)), window=0.10)
assert sum(any(abs(t - s) < 0.006 for t, _ in ev) for s in shots_all) == len(shots_all), \
    "a fast split right after an echo must not be merged into the previous shot"
print("  fast 0.12 s split after an echo kept as its own shot; weak click before a shot ignored")
print("OK")
