"""The title card: one renderer for both the preview and the export, with placement and motion."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import intro_card as IC
from ipsc.match import Intro, Match

W, H = 640, 360


def card(**kw):
    i = Intro(enabled=True, title="JUL-MATCHEN", subtitle="EXEMPEL PK", seconds=4.0)
    for k, v in kw.items():
        setattr(i, k, v)
    return i


def diff(a, b):
    return int((np.abs(a.astype(int) - b.astype(int)) > 12).sum())


def ink(img):
    """How much of the frame is not the background - a rough measure of how much text is drawn."""
    return int((img.max(axis=2) > 60).sum())


# --- the same inputs always draw the same frame ---------------------------
a = IC.render_bgr(card(), W, H, 0.5)
assert a.shape == (H, W, 3)
assert diff(a, IC.render_bgr(card(), W, H, 0.5)) == 0, "a given moment must always look the same"

# --- placement actually moves the words -----------------------------------
top = IC.render_bgr(card(title_y=0.15, sub_y=0.28), W, H, 0.5)
low = IC.render_bgr(card(title_y=0.75, sub_y=0.88), W, H, 0.5)
assert diff(top, low) > 400, "moving the title down the frame must change the picture"
rows_top = np.where(top.max(axis=(1, 2)) > 60)[0]
rows_low = np.where(low.max(axis=(1, 2)) > 60)[0]
assert rows_top.mean() < rows_low.mean(), "y really is measured down the frame"
left = IC.render_bgr(card(title_x=0.1, text_align="left"), W, H, 0.5)
right = IC.render_bgr(card(title_x=0.9, text_align="right"), W, H, 0.5)
cols_l = np.where(left.max(axis=(0, 2)) > 60)[0]
cols_r = np.where(right.max(axis=(0, 2)) > 60)[0]
assert cols_l.mean() < cols_r.mean(), "x really is measured across the frame"

# --- size ------------------------------------------------------------------
small = IC.render_bgr(card(title_size=0.5), W, H, 0.5)
big = IC.render_bgr(card(title_size=2.0), W, H, 0.5)
assert ink(big) > ink(small) * 1.8, f"bigger text should cover more: {ink(small)} vs {ink(big)}"

# --- every animation moves, and settles ------------------------------------
for key, _label in IC.TEXT_ANIMS:
    frames = [IC.render_bgr(card(text_anim=key, anim_ms=900), W, H, p) for p in (0.02, 0.5, 0.99)]
    mid = frames[1]
    if key == "none":
        assert diff(frames[0], mid) == 0, "'None' must not animate at all"
        continue
    assert diff(frames[0], mid) > 100, f"{key} should differ at the start"
    assert diff(mid, frames[2]) > 100, f"{key} should differ at the end"
# the typewriter really types: less text early than late
tw_early = ink(IC.render_bgr(card(text_anim="typewriter", anim_ms=1500), W, H, 0.06))
tw_mid = ink(IC.render_bgr(card(text_anim="typewriter", anim_ms=1500), W, H, 0.5))
assert tw_early < tw_mid, "the typewriter should have drawn fewer letters early on"

# --- the picture, its size and its motion ---------------------------------
import cv2
pic = os.path.join(tempfile.mkdtemp(prefix="ipsc-card-"), "bg.png")
# A grid, not two flat halves: a centred zoom on a symmetric image looks identical at every scale,
# so flat colour would make the motion tests pass or fail for the wrong reason.
img = np.zeros((400, 700, 3), np.uint8)
for gx in range(0, 700, 40):
    cv2.line(img, (gx, 0), (gx, 399), (60 + gx % 180, 120, 220 - gx % 180), 3)
for gy in range(0, 400, 40):
    cv2.line(img, (0, gy), (699, gy), (220 - gy % 180, 90, 40 + gy % 180), 3)
cv2.circle(img, (140, 110), 55, (255, 255, 255), -1)
cv2.imwrite(pic, img)

plain = IC.render_bgr(card(), W, H, 0.5)
withpic = IC.render_bgr(card(image=pic), W, H, 0.5)
assert diff(plain, withpic) > 20000, "a background picture must show"
assert diff(IC.render_bgr(card(image=pic, image_fit="contain"), W, H, 0.5),
            IC.render_bgr(card(image=pic, image_fit="cover"), W, H, 0.5)) > 2000, "fit changes the framing"
assert diff(IC.render_bgr(card(image=pic, image_scale=0.5), W, H, 0.5), withpic) > 2000, "size changes it"
dark = IC.render_bgr(card(image=pic, image_dim=0.9), W, H, 0.5)
assert dark.mean() < withpic.mean(), "darkening must actually darken"
for key, _label in IC.IMAGE_ANIMS:
    s0 = IC.render_bgr(card(image=pic, image_anim=key), W, H, 0.05)
    s1 = IC.render_bgr(card(image=pic, image_anim=key), W, H, 0.95)
    moved = diff(s0, s1)
    if key == "none":
        assert moved == 0, "'Still' must not move the picture"
    else:
        assert moved > 500, f"{key} should move the picture, got {moved}"

# a picture that is not there must not stop the card drawing
assert IC.render_bgr(card(image="/no/such/file.png"), W, H, 0.5).shape == (H, W, 3)

# --- an older match file keeps where its words were ------------------------
import json
old = {"intro": {"enabled": True, "title": "T", "text_pos": "bottom", "text_align": "right",
                 "seconds": 3.0}, "entries": []}
m = Match.from_json(json.dumps(old), "")
assert abs(m.intro.title_y - 0.66) < 1e-6, "a card saved before exact placement keeps its position"
assert abs(m.intro.title_x - 0.93) < 1e-6
assert m.intro.text_anim == "fade" and m.intro.title_size == 1.0, "and gets sensible defaults"
print("OK")
