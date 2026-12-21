"""Marking a stage win, and the gold treatment it gets on the result screen."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.overlay import Style, draw_end_screen
from ipsc.models import Project, Track, Shooter
from ipsc.theme import default_theme

sty = Style(default_theme(), {})
W, H = 1280, 720


def track(win=False, time=24.18, points=142, name="Andersson", vid="a.mp4"):
    sh = Shooter("Johan", name, club="Stockholm PK", discipline="Production")
    sh.alpha, sh.charlie, sh.delta, sh.mike = 20, 6, 2, 0
    sh.rounds_fired, sh.official_time, sh.score, sh.stage_win = 32, time, points, win
    t = Track(video_path=vid, shooter=sh)
    t.beep_time = 0.0
    t.set_shots([0.9 + 0.6 * k for k in range(28)])
    return t


def render(tracks, anim=None):
    img = QImage(W, H, QImage.Format.Format_RGB888)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    draw_end_screen(p, sty, W, H, tracks, "IPSC", "STAGE 4", 1.0, "none", min_shots=28, anim=anim)
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(H, img.bytesPerLine())[:, :W * 3]
    return a.reshape(H, W, 3).copy()          # a view dies with the QImage


def diff(a, b):
    return int((np.abs(a.astype(int) - b.astype(int)) > 12).sum())


def warmth(a):
    """How gold the picture is overall: the sunburst, rim, sparkles and badge are all warm.

    Counting "gold pixels" by threshold does not work here - the theme's own amber accents swamp
    the difference - but mean red-minus-blue separates the two cleanly.
    """
    return float((a[..., 0].astype(int) - a[..., 2].astype(int)).mean())


plain, won = render([track(False)]), render([track(True)], 0.45)
assert diff(plain, won) > 50000, "a stage win must visibly transform the card"
assert warmth(won) > warmth(plain) + 8, "the win treatment is gold"

# animation is optional: with it off the card still reads as a win, it just holds still
still = render([track(True)], None)
assert warmth(still) > warmth(plain) + 8, "the gold look does not depend on animation"
assert diff(still, render([track(True)], None)) == 0, "static must be reproducible"
assert diff(won, render([track(True)], 0.45)) == 0, "animated must be reproducible at a given moment"
assert diff(render([track(True)], 0.2), render([track(True)], 0.65)) > 10000, "the sweep must move"

# a shooter not marked is untouched, however the screen is animated
assert diff(plain, render([track(False)], 0.45)) == 0, "no win, no effects"

# two shooters: the better run is called automatically, and gets the treatment
a, b = track(False, time=22.0, vid="a.mp4"), track(False, time=31.0, name="Berg", vid="b.mp4")
tie = render([track(False, time=24.0), track(False, time=24.0, name="Berg", vid="b.mp4")])
assert warmth(render([a, b])) > warmth(tie) + 4, "the quicker of two runs should be marked a win"

# the hand-marked flag survives a save and load, and older projects default to off
pr = Project(tracks=[track(True)])
assert Project.from_json(pr.to_json()).tracks[0].shooter.stage_win is True
assert Shooter().stage_win is False
print("OK")
