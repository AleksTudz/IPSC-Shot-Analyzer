"""A drawn fault line is binding on every tracker, not just the top-down one.

The limits the user draws were only ever consulted by the top-down tracker. Every other path -
the person detector and the fallback shooter tracker - never saw them, so on those the trace
sailed straight through the fault lines and no amount of redrawing changed anything.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import faultlines  # noqa: E402

# An L-shaped bay, like a real stage: strongly concave, so a straight line between two points
# inside it passes outside.
BAY = [(0.10, 0.10), (0.45, 0.10), (0.45, 0.60), (0.90, 0.60), (0.90, 0.90), (0.10, 0.90)]

m = faultlines.limit_mask([BAY], [])
assert m is not None
inside = float((m > 0).mean())
print(f"the drawn bay covers {inside:.1%} of the frame")
assert 0.15 < inside < 0.55, inside

# a trace that walks the bay, then gets handed to something out on the gravel and comes back
good = [(0.0, 0.20, 0.20), (0.1, 0.30, 0.40), (0.2, 0.40, 0.55)]
stray = [(0.3, 0.75, 0.25), (0.4, 0.80, 0.20)]          # well outside, up on the spoil heap
back = [(0.5, 0.60, 0.75), (0.6, 0.80, 0.80)]
out, held = faultlines.hold_inside(good + stray + back, [BAY], [])
print(f"samples held: {held} of {len(out)}")
assert held == len(stray), held
assert [p[0] for p in out] == [p[0] for p in good + stray + back], "timing must not change"
for t, x, y in out:
    n = m.shape[0]
    assert m[int(round(y * n)), int(round(x * n))], f"sample at {t}s is still outside: {x},{y}"
assert out[3][1:] == good[-1][1:], "a stray sample should hold the last known good position"
assert out[5][1:] == back[0][1:], "a real sample after the stray must be kept"
print("every sample is inside the fault lines, and the good ones are untouched")

# a path alone is tighter than the bay and wins where both are drawn
line = [(0.20, 0.20), (0.20, 0.80)]
mp = faultlines.limit_mask([BAY], [line])
assert mp is not None and float((mp > 0).mean()) < inside / 2
_, held2 = faultlines.hold_inside([(0.0, 0.20, 0.30), (0.1, 0.40, 0.30)], [BAY], [line])
print(f"with a path drawn too, {held2} of 2 samples held")
assert held2 == 1, "a sample inside the bay but off the walked path must be held"

# nothing drawn means no limit, not an empty stage
out3, held3 = faultlines.hold_inside(good + stray, [], [])
assert held3 == 0 and out3 == good + stray
print("with nothing drawn the trace is left alone")
