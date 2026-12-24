"""Finding the fault lines, which are red on every stage.

The shape wanted is the corridor the shooter walks, and it is concave - it bends round bays
and berms. A convex hull is therefore the wrong tool: on the stage this was built against, a
hull of the markings swallowed the spoil heap the trace was being lost to, which is precisely
the thing the area exists to exclude.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ipsc.faultlines import detect  # noqa: E402

W, H = 960, 540
rng = np.random.default_rng(3)

def gravel(seed=3):
    """Grey gravel: the brightness varies, the colour does not.

    Noising the three channels independently instead would make coloured speckle, and a
    few thousand stray red specks spread over the frame are enough to merge into one band
    covering everything - which is a property of the fake gravel, not of any real bay.
    """
    r = np.random.default_rng(seed)
    lum = r.normal(105, 12, (H, W, 1)).clip(40, 190)
    tint = r.normal(0, 2.0, (H, W, 3))           # the little colour real gravel does have
    return (lum + tint).clip(0, 255).astype(np.uint8)


# a bay: grey gravel, a red-taped corridor bending round a pale heap in the middle
bay = gravel()
# The heap sits in the notch of the L: outside the area a competitor may use, but inside any
# convex hull of the markings. That placement is the whole point - it is where the real spoil
# heap sat relative to the real corridor, and it is what a hull gets wrong.
cv2.circle(bay, (360, 240), 28, (150, 196, 224), -1)
# Fault lines bound the area a competitor may use, so they close: an L-shaped bay, with the
# bend that makes a convex hull useless - a hull of these corners covers the heap as well.
CORRIDOR = [(120, 80), (120, 460), (440, 460), (440, 300), (300, 300), (300, 80)]
cv2.polylines(bay, [np.array(CORRIDOR, np.int32)], True, (36, 34, 190), 7)   # red tape, BGR
area = detect(bay)
assert area, "no area found from plain red tape on gravel"
poly = np.array([[int(x * W), int(y * H)] for x, y in area], np.int32)
share = cv2.contourArea(poly) / (W * H) * 100
print(f"{len(area)} corners, covering {share:.1f}% of the bay")

inside = (200, 400)      # on the shooter's side of the tape, in the long arm of the L
assert cv2.pointPolygonTest(poly, inside, False) >= 0, "the corridor itself fell outside"
assert cv2.pointPolygonTest(poly, (360, 240), False) < 0, "the heap is inside the suggested area"
assert cv2.pointPolygonTest(poly, (880, 500), False) < 0, "the far corner of the bay is inside"
# The bend has to survive. A convex hull of the same markings is the obvious shortcut and
# the wrong one: check that it really would swallow the heap, so this test is holding the
# detector to something a hull could not do.
hull = cv2.convexHull(np.array(CORRIDOR, np.int32))
assert cv2.pointPolygonTest(hull, (360, 240), False) >= 0, \
    "the fake bay is too kind - even a convex hull would exclude the heap here"
assert share < 45, f"the suggestion covers {share:.0f}% of the frame, which constrains nothing"
print("corridor in, heap out, far corner out - the bend survives")

# a bay with no markings in shot must say so rather than invent an area
plain = gravel(9)
assert detect(plain) is None, "invented an area out of bare gravel"
# and a single scrap of red is not a stage
scrap = plain.copy()
cv2.circle(scrap, (500, 300), 6, (36, 34, 190), -1)
assert detect(scrap) is None, "a scrap of red was taken for a stage"
print("no markings, or a scrap of red: says nothing rather than guessing")
