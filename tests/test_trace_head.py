"""The head of the trace is where the shooter is now, not where the last sample was.

The marker over the shooter is placed by trace_point_at(), which interpolates between
samples. The path was drawn from the samples alone, stopping at the newest one at or before
the current time, so at twelve samples a second it trailed the marker by up to a whole
sample. On a shooter who is moving that is tens of pixels, and it reads in the picture as the
line failing to follow them.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.models import Shooter, Track  # noqa: E402
from ipsc.overlay import draw_trace, trace_point_at  # noqa: E402
from ipsc.theme import default_theme  # noqa: E402
from ipsc.overlay import Style  # noqa: E402

W = H = 600
FPS = 12.0

# a shooter walking steadily across the frame, sampled twelve times a second
tr = [(10.0 + i / FPS, 0.10 + 0.012 * i, 0.50) for i in range(40)]
t = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
t.trace = tr
t.set_shots([10.0 + i for i in range(1, 30)])      # keeps the path growing past our test time

sty = Style(default_theme())
rect = QRectF(0, 0, W, H)


def head_of_line(src_t, track=None):
    """Where the drawn path actually ends, in pixels.

    This is the outermost drawn pixel, so it sits half a stroke past the path's last point.
    The stroke is the same width in every render here, so that offset cancels when two
    renders are compared with each other - which is why nothing below compares this to an
    absolute position.
    """
    img = QImage(W, H, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    draw_trace(p, sty, rect, track if track is not None else t, src_t, QColor(255, 210, 60))
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(H, img.bytesPerLine() // 4, 4)[:, :W]
    on = a[:, :, 3] > 40
    xs = np.nonzero(on.any(axis=0))[0]
    assert xs.size, "nothing was drawn"
    return float(xs.max())


# Halfway between two samples is the worst case: the path could only stop at the earlier of
# the two, while the marker was already halfway to the later one.
mid = 10.0 + 6.5 / FPS
one_sample = 0.012 * W

# The yardstick: the same shooter, in the same place, but with a sample landing exactly on
# the moment being drawn. That path has nothing to interpolate, so wherever it ends is where
# a correct head belongs - and it is drawn with the same stroke, so the cap cancels out.
exact = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
exact.trace = sorted(tr + [(mid, trace_point_at(tr, mid)[0], trace_point_at(tr, mid)[1])])
exact.set_shots(t.sorted_shots())

got, yard = head_of_line(mid), head_of_line(mid, exact)
print(f"line ends at x={got:.1f}px; with a sample on the moment, x={yard:.1f}px; "
      f"difference {abs(got - yard):.1f}px")
assert abs(got - yard) < 1.5, (
    f"the head is {abs(got - yard):.1f}px from where a sample on the moment would put it, "
    f"against the {one_sample:.1f}px the shooter covers between samples")
print(f"the head is on the moment, not up to {one_sample:.1f}px behind it")

# And it must still stop growing where it always did, at the last shot.
t2 = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
t2.trace = tr
t2.set_shots([10.5])
frozen = head_of_line(10.5 + 2.0, t2)
at_shot = head_of_line(10.5, t2)
assert abs(frozen - at_shot) < 2.0, "the path kept growing after the last shot"
print("still stops at the last shot, as before")
