"""Start beep: your own (loud) timer wins over a faint beep from a neighbouring bay.  python tests/test_beep.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import detect                      # noqa: E402
from ipsc.media import AUDIO_SR as SR        # noqa: E402

rng = np.random.default_rng(1)
a = rng.normal(0, 0.01, 40 * SR).astype(np.float32)


def tone(t, f, dur, amp):
    i = int(t * SR)
    a[i:i + int(dur * SR)] += amp * np.sin(2 * np.pi * f * np.arange(int(dur * SR)) / SR)


tone(1.45, 2695, 0.55, 0.02)       # neighbouring bay: long, clean, but ~30 dB quieter
tone(24.02, 2297, 0.50, 0.6)       # your own timer
tone(30.0, 3000, 0.3, 0.03)        # another faint beep later
b = detect.detect_beep(a)
assert b and abs(b.time - 24.02) < 0.01, b
print(f"beep found at {b.time:.3f} s (own timer at 24.020, faint neighbour at 1.450)")

a[:] = rng.normal(0, 0.01, a.size)
tone(3.0, 2500, 0.4, 0.5)          # two equally loud beeps (e.g. a restart): the first one
tone(20.0, 2500, 0.4, 0.5)
b = detect.detect_beep(a)
assert b and abs(b.time - 3.0) < 0.01, b
print("equal beeps: the earliest is used")
print("OK")
