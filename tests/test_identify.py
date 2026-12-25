"""Identify shooter: a box around everybody, click one. And only the shooter crosses over as a ghost."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402
from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = QApplication.instance() or QApplication([])
from ipsc import autofind, follow  # noqa: E402
from ipsc.overlay import ghost_blend  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402
from ipsc.ui.video_view import VideoView  # noqa: E402

# --- clicking -----------------------------------------------------------------
v = VideoView()
v.resize(800, 600)                                   # taller than the picture: bars above and below
v.set_image(QImage(1600, 900, QImage.Format_RGB32))
v.show()
got, gone = [], []
v.personPicked.connect(got.append)
v.pickCancelled.connect(lambda: gone.append(1))
one, two = (0.1, 0.2, 0.1, 0.3), (0.6, 0.5, 0.05, 0.2)
v.set_pick_mode(True, [one, two], "Click the shooter")


def click(x, y):
    QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, v._from_norm((x, y)).toPoint())


click(0.4, 0.4)
assert not got and v.pick_mode, "a click beside everybody chooses nobody"
click(0.62, 0.6)
assert got == [two] and not v.pick_mode
v.set_pick_mode(True, [(0.0, 0.0, 0.9, 0.9), two], "")
click(0.62, 0.6)
assert got[-1] == two, "where boxes overlap, the smaller one is meant"
v.set_pick_mode(True, [one], "")
QTest.keyClick(v, Qt.Key_Escape)
assert gone and not v.pick_mode
before = v.grab().toImage()
v.set_pick_mode(True, [one], "hint")
assert v.grab().toImage() != before, "the boxes must be drawn"
v.set_pick_mode(False)

# --- the controls that are gone, and the one that came ---------------------------
w = MainWindow()
names = [b.text().replace("&&", "&") for b in w.move_group.findChildren(QPushButton)]
print("buttons:", names)
assert "Identify shooter" in names and "Find shooter automatically" in names
assert not {"Draw box & track", "Draw shooting area", "Draw path", "Find fault lines", "Clear limits"} & set(names)
assert not any("Wrong person" in n for n in names)

# --- a moment with people in it -----------------------------------------------------


def mover(a, b, x):
    t = np.arange(a, b, 1 / 15)
    return np.array([(q, x + 20 * (q - a), 200.0, 30, 50, 900) for q in t])


crowd = dict(tracks=[mover(0, 4, 100), mover(3, 9, 300), mover(3.5, 5, 500), mover(6, 6.3, 700)])
t = autofind.best_moment(crowd, 2.0)
assert 3.3 <= t <= 4.1, f"three are in the picture at 3.5-4 s, not at {t}"

late = dict(tracks=crowd["tracks"] + [mover(30, 34, 50 * k) for k in range(8)])
assert autofind.best_moment(late, 2.0) < 11, "not when everybody walks out after the run"

# --- when they ran: a jump to somebody else after a gap is not a sprint --------------------
run = [(k / 24, 0.1 + (0.0 if k < 72 else min(0.2, 0.15 * (k / 24 - 3))), 0.5) for k in range(192)]
run += [(9 + k / 24, 0.9 - 0.4 * k / 24, 0.9) for k in range(30)]
at = autofind.top_speed_at(run, 5.0)
assert 2.9 < at < 4.5, f"ran at 3-4.3 s, not at {at:.1f}"

# --- picking the same person fills a gap; another replaces the line --------------------
walk = [(k / 24, 0.2 + 0.01 * k / 24, 0.5) for k in range(240)]
part = walk[:96] + walk[168:]
assert follow.same_person(part, walk, 0.1)
assert not follow.same_person(part, [(a, x + 0.3, y) for a, x, y in walk], 0.1)
assert follow.merge(part, follow.BY, walk) == walk

# --- ghost: the shooter, and nothing else of the second video ----------------------------
rng = np.random.default_rng(1)
bay = np.repeat(rng.integers(90, 130, (270, 480, 1), np.uint8), 3, 2)
second = np.clip(bay.astype(int) - 45, 0, 255).astype(np.uint8)       # another light altogether
second[120:170, 200:225] = 235                                          # shooter 2
second[60:110, 380:405] = 235                                           # their RO
out = ghost_blend(bay, second, QColor(110, 140, 185), 0.5, (212.0, 145.0, 50.0))
moved = np.abs(out.astype(int) - bay).max(2) > 12
print(f"changed by the ghost: {moved.mean():.1%} of the picture")
assert moved[125:165, 203:222].mean() > 0.9, "the shooter must be there"
assert not moved[:, 300:].any() and not moved[:, :120].any() and not moved[230:].any(), "and nothing else"
print("everybody can be chosen, and only the shooter crosses over")
