"""The vertical (9:16) reframe for Instagram."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from ipsc import outputs, vertical
from ipsc.models import ExportSettings

# --- the preset says what Instagram asks for ------------------------------
ig = next(p for p in outputs.PRESETS if p.key == "instagram")
assert ig.aspect == "9:16" and ig.height == 1920 and ig.max_fps == 30, \
    "Instagram: 9:16, 1080x1920, at least 30 fps"
assert vertical.REEL_W == 1080 and vertical.REEL_H == 1920
assert vertical.REEL_W >= 720, "Instagram's minimum resolution is 720 px"
assert abs(vertical.REEL_H / vertical.REEL_W - 16 / 9) < 1e-6
assert ExportSettings().aspect == "", "other presets are unchanged"

# --- the frame is fitted, never cropped -----------------------------------
x, y, w, h = vertical.fit_box(1920, 1080)
assert (x, w) == (0, 1080), "a landscape frame uses the full width"
assert h == 608 and 0 < y < 1920, "and is centred vertically"
assert y + h <= 1920
# a tall source fits by height instead, still whole
x2, y2, w2, h2 = vertical.fit_box(1080, 2400)
assert h2 == 1920 and w2 <= 1080 and y2 == 0

# --- rendering -------------------------------------------------------------
rng = np.random.default_rng(3)
frame = rng.integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
out = vertical.to_vertical(frame)
assert out.shape == (1920, 1080, 3) and out.dtype == np.uint8

# the clip itself is reproduced in the middle band, and the backdrop is dimmer than it
band = out[y:y + h, x:x + w]
assert band.mean() > out[:y].mean() * 1.4, "the backdrop must be darker than the clip"
assert out[:y].std() < frame.std(), "and blurred, so less detailed"
assert vertical.to_vertical(frame).tobytes() == out.tobytes(), "same frame in, same frame out"

# a solid colour keeps its colour where the clip sits
solid = np.zeros((1080, 1920, 3), np.uint8)
solid[:, :] = (20, 180, 240)
o2 = vertical.to_vertical(solid)
mid = o2[960, 540]
assert abs(int(mid[1]) - 180) < 12 and abs(int(mid[2]) - 240) < 12, f"clip colour should survive, got {mid}"
assert o2[40, 540].mean() < solid.mean(), "the backdrop is dimmed"

# degenerate inputs must not throw
assert vertical.to_vertical(np.zeros((0, 0, 3), np.uint8)).shape == (1920, 1080, 3)
assert vertical.to_vertical(np.zeros((4, 4, 3), np.uint8)).shape == (1920, 1080, 3)
print("OK")
