"""A drawn box goes to the tracker built for the camera that shot the clip.

The stage's mode does not say where the camera was. A single-video stage is in HUD mode
whether it was filmed from a chest cam or from a drone over the bay, and the camera is a
setting on the clip itself. Routing on the mode sent every drone clip in a HUD stage to the
person detector, which cannot see anybody from straight above: the box was drawn, nothing was
found in it, and the trace never reached the tracker meant for that picture.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.models import MODE_HUD, MODE_SBS, MODE_TOPDOWN, Project, Shooter, Track  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402


class _Stub:
    """Only the two things _from_above actually reads."""


def from_above(mode, camera):
    pr = Project(mode=mode, tracks=[Track(video_path="x.mp4", shooter=Shooter("A", "B"))])
    pr.tracks[0].camera = camera
    s = _Stub()
    s.project = pr
    s.active_track = lambda: pr.tracks[0]
    return MainWindow._from_above(s)


# The clip's own camera decides, whatever the stage is called.
for mode in (MODE_HUD, MODE_TOPDOWN, MODE_SBS):
    assert from_above(mode, "topdown") is True, f"{mode}: a drone clip must go to the top-down tracker"
    assert from_above(mode, "hud") is False, f"{mode}: a chest-cam clip must not"

# This is the one that broke: a single-video stage filmed from above.
assert from_above(MODE_HUD, "topdown") is True

# With no camera set the clip follows the stage, which is what it has always done.
assert from_above(MODE_HUD, "") is False
assert from_above(MODE_TOPDOWN, "") is True
assert from_above(MODE_SBS, "") is True

# No stage open, or no clip in it: nothing to trace, and no exception either.
s = _Stub()
s.project = None
s.active_track = lambda: None
assert MainWindow._from_above(s) is False
pr = Project(mode=MODE_HUD, tracks=[])
s2 = _Stub()
s2.project = pr
s2.active_track = lambda: None
assert MainWindow._from_above(s2) is False
print("routing: the camera on the clip decides which tracker gets the box, not the stage's mode")
