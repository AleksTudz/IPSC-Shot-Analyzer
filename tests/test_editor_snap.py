"""Snapping, and the per-element colours and text size.

Two things the overlay editor gained: a dragged element lines itself up with the edges and
centres of the others, and every element can be dressed on its own rather than only through
the theme. Both are checked here without a mouse: the snap arithmetic directly, and the
styling by rendering the same element twice and measuring the difference.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer, RC, Style, element_rect  # noqa: E402
from ipsc.theme import Element, Theme  # noqa: E402
from ipsc.ui.overlay_editor import snap_axis  # noqa: E402

# --- snapping ---------------------------------------------------------------------------------
# a box 100 wide sitting at 212, with a guide at 210: its left edge is 2 away, so it goes there
dx, line = snap_axis((212, 262, 312), [210, 500, 900], thr=6)
assert (round(dx, 3), line) == (-2.0, 210), (dx, line)
# the nearest wins even when several are in range, whichever edge it belongs to
dx, line = snap_axis((212, 262, 312), [208, 313], thr=6)
assert line == 313 and round(dx, 3) == 1.0, (dx, line)
# nothing within reach: left exactly where it was
assert snap_axis((212, 262, 312), [100, 400], thr=6) == (0.0, None)
# a centre line counts as much as an edge
dx, line = snap_axis((212, 262, 312), [264], thr=6)
assert line == 264 and round(dx, 3) == 2.0, (dx, line)
print("snap: nearest edge or centre within reach wins, otherwise nothing moves")

# --- per-element colour and text size ---------------------------------------------------------
V = str(Path(__file__).resolve().parent / "testdata" / "hud60.mp4")
info = probe(V)
FRAME = np.full((info.height, info.width, 3), 60, np.uint8)


def px(img: QImage) -> np.ndarray:
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :3].copy()


def frame(**params) -> np.ndarray:
    sh = Shooter("Johan", "Andersson")
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 9, 3, 1, 4.2
    pr = Project(mode="hud", stage_name="Stage 3", tracks=[Track(video_path=V, shooter=sh)])
    pr.tracks[0].beep_time = 1.0
    pr.tracks[0].set_shots([1.5 + 0.3 * k for k in range(13)])
    pr.theme.elements = [Element("text", 0.5, 0.5, align="center",
                                 params=dict(text="HELLO", size=40, background=True, **params))]
    return px(Composer(pr, [info]).compose(2.0, [FRAME], scale=1.0))


plain = frame()
red = frame(color="#FFFF0000")
assert np.abs(plain.astype(int) - red.astype(int)).sum() > 0, "the colour override changed nothing"
r = red[..., 2].astype(int) - red[..., 1].astype(int) - red[..., 0].astype(int)
assert int((r > 120).sum()) > 200, f"the text is not red ({int((r > 120).sum())} px)"
print("colour: an element can be coloured on its own, not only through the theme")

# Text size is a multiplier on the lettering, so the element - and the box around it - grows.
def box(k):
    el = Element("text", 0.5, 0.5, align="center",
                 params=dict(text="HELLO", size=40, background=True, text_scale=k))
    rc = RC(Style(Theme()), Track(video_path=V, shooter=Shooter("A", "B")), 0, 0.0, "ipsc", "", 0,
            __import__("PySide6.QtCore", fromlist=["QRectF"]).QRectF(0, 0, 1280, 720))
    return element_rect(rc, el, 1.0)


small, big = box(1.0), box(1.6)
assert big.width() > small.width() * 1.3, (small.width(), big.width())
assert big.height() > small.height() * 1.2, (small.height(), big.height())
print(f"text size: 1.6x makes the box {big.width() / small.width():.2f}x wider, so layout follows the text")
