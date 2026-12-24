"""Fitting a cover picture to a frame it is not the shape of.

Something has to give: the sides get cut off, or the picture sits inside the frame with space
around it, or it is stretched. Which is right depends on what is in the picture, so the app
asks - and the arithmetic that answers "how will it look" is the same arithmetic that draws
it, so the preview cannot disagree with the export.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.intro_card import place  # noqa: E402
from ipsc.ui.cover_dialog import misfits  # noqa: E402

W, H = 1920, 1080          # a landscape frame
SRC_W, SRC_H = 1000, 1000  # a square picture: too tall for it, too wide for a vertical one

# --- crop to fill: no gaps, and the overflow is what gets cut --------------------------------
x, y, iw, ih = place(SRC_W, SRC_H, W, H, "cover")
assert iw >= W - 0.5 and ih >= H - 0.5, (iw, ih)
assert x <= 0.5 and y <= 0.5, (x, y)
assert abs(iw / ih - SRC_W / SRC_H) < 0.01, "cropping must not distort the picture"
print(f"crop to fill: {iw:.0f}x{ih:.0f} at ({x:.0f},{y:.0f}) — fills {W}x{H}, keeps its shape")

# Which part survives is the caller's choice - but only on the axis that actually overflows.
# A square picture cropped to 16:9 hangs over the top and bottom, not the sides, so a wide
# one is the case to test left-and-right with.
PAN_W, PAN_H = 3000, 1000   # a panorama: wider than 16:9, so the sides are what spill over
left = place(PAN_W, PAN_H, W, H, "cover", 1.0, 0.0, 0.5)
right = place(PAN_W, PAN_H, W, H, "cover", 1.0, 1.0, 0.5)
mid = place(PAN_W, PAN_H, W, H, "cover", 1.0, 0.5, 0.5)
assert left[2] > W, "a panorama should overflow sideways, or there is nothing to choose"
assert left[0] == 0.0, left
assert abs(right[0] + (right[2] - W)) < 0.01, right
assert left[0] > mid[0] > right[0], (left[0], mid[0], right[0])
print(f"panorama in 16:9 — left edge x={left[0]:.0f}, middle x={mid[0]:.0f}, right edge x={right[0]:.0f}")

# the square overflows top and bottom in the same frame, so there it is y that moves
top = place(SRC_W, SRC_H, W, H, "cover", 1.0, 0.5, 0.0)
bot = place(SRC_W, SRC_H, W, H, "cover", 1.0, 0.5, 1.0)
assert top[3] > H, "a square should overflow vertically in a landscape frame"
assert top[1] == 0.0 and bot[1] < top[1], (top, bot)
assert top[0] == bot[0], "the sides do not overflow, so x must not move"
print(f"square in 16:9 — top y={top[1]:.0f}, bottom y={bot[1]:.0f}, x fixed at {top[0]:.0f}")

# and the other way round in a vertical frame: the square now spills over the sides
tall = place(SRC_W, SRC_H, 1080, 1920, "cover", 1.0, 0.0, 0.5)
assert tall[2] > 1080 and tall[0] == 0.0, tall
print(f"square in 9:16 — spills sideways instead: {tall[2]:.0f} wide in a 1080 frame")

# --- fit inside: the whole picture, centred, with space around it ----------------------------
x, y, iw, ih = place(SRC_W, SRC_H, W, H, "contain")
assert iw <= W + 0.5 and ih <= H + 0.5, (iw, ih)
assert abs(x - (W - iw) / 2) < 0.01 and abs(y - (H - ih) / 2) < 0.01, "should be centred"
assert abs(iw / ih - SRC_W / SRC_H) < 0.01
print(f"fit inside: {iw:.0f}x{ih:.0f}, centred with {x:.0f}px either side")

# nothing to choose when the whole picture is inside, so the offsets are ignored
assert place(SRC_W, SRC_H, W, H, "contain", 1.0, 0.0, 0.0) == place(SRC_W, SRC_H, W, H, "contain", 1.0, 1.0, 1.0)
print("fit inside: position has nothing to do, and does nothing")

# --- stretch: exactly the frame, shape be damned ---------------------------------------------
x, y, iw, ih = place(SRC_W, SRC_H, W, H, "stretch")
assert (round(iw), round(ih)) == (W, H) and (x, y) == (0.0, 0.0)
print("stretch: exactly the frame")

# --- zoom ------------------------------------------------------------------------------------
_x, _y, iw2, _ih2 = place(SRC_W, SRC_H, W, H, "cover", 1.5)
assert iw2 > iw * 1.0, "zoom should enlarge"
print(f"zoom 1.5x: {iw2:.0f} wide against {place(SRC_W, SRC_H, W, H, 'cover')[2]:.0f} at 1.0x")

# --- only ask when it actually does not fit ---------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    def made(w, h, name):
        p = os.path.join(d, name)
        QImage(w, h, QImage.Format_RGB32).save(p)
        return p

    assert misfits(made(1000, 1000, "square.png"), 1920, 1080) is True
    assert misfits(made(1920, 1080, "wide.png"), 1920, 1080) is False
    assert misfits(made(1280, 720, "also_wide.png"), 1920, 1080) is False      # same shape, smaller
    assert misfits(made(1080, 1920, "tall.png"), 1920, 1080) is True
    assert misfits(made(1080, 1920, "tall.png"), 1080, 1920) is False
    assert misfits("", 1920, 1080) is False
    assert misfits(os.path.join(d, "nope.png"), 1920, 1080) is False
print("asking: only when the shapes genuinely differ, never for a picture that already fits")

# --- the defaults must render exactly as they did before this was added ----------------------
# Old behaviour was: scale the picture to fill (or fit) the frame, then centre the overflow.
# place() with the default anchor has to agree with that, or every match made before today
# opens looking different.
for fit_mode, expand in (("cover", True), ("contain", False)):
    k = (max(W / SRC_W, H / SRC_H) if expand else min(W / SRC_W, H / SRC_H))
    was_w, was_h = SRC_W * k, SRC_H * k
    was_x, was_y = (W - was_w) / 2, (H - was_h) / 2      # centred, as the old code drew it
    now = place(SRC_W, SRC_H, W, H, fit_mode)
    assert abs(now[0] - was_x) < 0.01 and abs(now[1] - was_y) < 0.01, (fit_mode, now, was_x, was_y)
    assert abs(now[2] - was_w) < 0.01 and abs(now[3] - was_h) < 0.01, (fit_mode, now)
print("defaults unchanged: existing matches open exactly as before")

# --- a zoom has to grow about its anchor, not crawl towards a corner -------------------------
# Growing the picture while its top-left stays put would walk the subject off into that corner.
def centre_at(scale, ax=0.5, ay=0.5):
    x, y, iw, ih = place(SRC_W, SRC_H, W, H, "cover", scale, ax, ay)
    return x + iw / 2, y + ih / 2

c1, c2 = centre_at(1.0), centre_at(1.4)
assert abs(c1[0] - c2[0]) < 0.01 and abs(c1[1] - c2[1]) < 0.01, (c1, c2)
print(f"centred zoom holds its centre at ({c1[0]:.0f},{c1[1]:.0f}) from 1.0x to 1.4x")

# anchored to an edge, that edge is what stays put as it grows
a1 = place(SRC_W, SRC_H, 1080, 1920, "cover", 1.0, 0.0, 0.5)
a2 = place(SRC_W, SRC_H, 1080, 1920, "cover", 1.6, 0.0, 0.5)
assert a1[0] == a2[0] == 0.0, (a1, a2)
print("anchored to the left edge, that edge stays at x=0 through the zoom")
