"""Two clips from different heights: the walls do not line up, and still only the shooter crosses over."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
import numpy as np
from PySide6.QtGui import QColor
from ipsc.overlay import ghost_blend

rng = np.random.default_rng(1)
ground = cv2.GaussianBlur(rng.integers(90, 160, (400, 600, 3), np.uint8), (0, 0), 2)
bay1, bay2 = ground.copy(), np.roll(ground, 5, 1)
for x in range(60, 600, 60):                        # posts, leaning another way from another height
    cv2.line(bay1, (x, 60), (x, 340), (150, 190, 220), 6)
    cv2.line(bay2, (x + 9, 60), (x - 9, 340), (150, 190, 220), 6)
second, him = bay2.copy(), np.zeros((400, 600), np.uint8)
cv2.ellipse(him, (270, 200), (12, 34), 0, 0, 360, 255, -1)
second[him > 0] = (40, 40, 210)

where = (270.0, 200.0, 80.0)
old = ghost_blend(bay1, second, QColor(110, 140, 185), 0.5, where)
new = ghost_blend(bay1, second, QColor(110, 140, 185), 0.5, where, bay2)
near = cv2.dilate(him, np.ones((21, 21), np.uint8)) > 0
spill = [float((np.abs(q.astype(int) - bay1).max(2) > 25)[~near].mean()) for q in (old, new)]
print(f"changed away from the shooter: {spill[0]:.2%} before, {spill[1]:.2%} now")
assert spill[1] < 0.003 and spill[1] < spill[0] / 3, spill
assert np.abs(new.astype(int) - bay1).max(2)[him > 0].mean() > 25, "the shooter is not there"

# Someone who does not stand out from the ground at all is still shown, softly, and not as a fog.
faint = ghost_blend(bay1, bay2, QColor(110, 140, 185), 0.5, where, bay2)
assert (np.abs(faint.astype(int) - bay1).max(2) > 60).mean() < 0.002
print("cut out of their own bay")
