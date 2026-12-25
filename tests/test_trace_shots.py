"""A shot leaves a dot on the movement trace, and throws out a ring as it is fired."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import overlay  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402

W, H = 1920, 1080


def where(t):
    """Runs right for 4 s, then stands at x = 0.7, swaying a little."""
    return (0.1 + 0.15 * t, 0.5) if t < 4 else (0.7 + 0.008 * np.sin(5 * t), 0.5 + 0.012 * np.cos(4 * t))


def frame(t, shots, major=True, style="dots"):
    tr = Track(video_path="x.mp4", shooter=Shooter("A", "B"), trace_size=0.12)
    tr.trace_full = [(k / 24, *where(k / 24)) for k in range(24 * 9)]
    tr.show_trace(major)
    tr.set_shots(shots)
    pr = Project(tracks=[tr])
    pr.theme.trace.update(marker_style=style, stops=False)
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    overlay.draw_trace(p, overlay.Style(pr.theme, {}), QRectF(0, 0, W, H), tr, t, QColor(255, 120, 0),
                       label_on=False)
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(H, W, 4)[:, :, :3].astype(int).copy()


def white_off_line(img, x, y, r=13):
    """White edge of a dot, looked for above the line itself."""
    cx, cy = int(x * W), int(y * H)
    return int((img[cy - r:cy - 6, cx - r:cx + r].min(2) > 200).sum())


late = [1.0, 2.0, 8.0]
img = frame(3.5, late)
here, there = white_off_line(img, *where(1.0)), white_off_line(img, *where(1.5))
print(f"white edge where a shot was fired {here}px, half a second later on the line {there}px")
assert here > 20 and there == 0 and white_off_line(img, *where(2.0)) > 20
assert white_off_line(frame(1.9, late), *where(2.0)) == 0, "no dot before the shot"


def ring(t):
    """How far from the shot anything reaches, straight up from the line."""
    x, y = where(2.0)
    col = frame(t, late)[:int(y * H), int(x * W)].max(1)
    lit = np.nonzero(col > 25)[0]
    return int(y * H) - int(lit[0]) if len(lit) else 0


r = [ring(2.0 + a) for a in (0.02, 0.12, 0.25, overlay.PULSE_S + 0.05)]
print("reach of the ring as it spreads, then after:", r)
assert r[0] < r[1] < r[2] and r[3] < r[0]

# A string fired standing still is one stop once tidied, and must still not look like one shot.
string = [5.0, 5.4, 5.8, 6.2, 8.5]
cx, cy = int(0.7 * W), int(0.5 * H)
def spread(img):
    ys, xs = np.nonzero(img[cy - 80:cy + 80, cx - 80:cx + 80].min(2) > 200)
    return int(np.ptp(ys))
one, many = spread(frame(8.0, [5.0, 8.5])), spread(frame(8.0, string))
print(f"height of the marks at a stop: {one}px for one shot, {many}px for four")
assert many > one + 6 and many < 90, "shots at a stop must fan out, but stay at the stop"

red = lambda a: int(((a[:, :, 2] > 180) & (a[:, :, 1] < 90) & (a[:, :, 0] < 90)).sum())   # noqa: E731
assert red(frame(3.5, late, style="numbers")) > 200 > red(frame(3.5, late))
print("a dot for every shot where it was fired, and a ring while it is fresh")
