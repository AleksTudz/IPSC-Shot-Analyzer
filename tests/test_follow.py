"""The shooter is followed among other people, and a lost shooter leaves a gap, not a guess."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2  # noqa: E402
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import follow  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Style, draw_trace, trace_point_at  # noqa: E402
from ipsc.theme import Theme  # noqa: E402

W, H, FPS, SECS = 960, 540, 24, 10
rng = np.random.default_rng(3)
g = cv2.GaussianBlur(rng.normal(110, 45, (H, W)).astype(np.float32), (0, 0), 1.2)
GROUND = np.clip(np.stack([g, g * 1.0, g * 1.03], 2), 0, 255).astype(np.uint8)


def person(f, x, y, shirt, legs):
    x, y = int(x), int(y)
    cv2.ellipse(f, (x - 6, y + 20), (6, 14), 0, 0, 360, legs, -1)
    cv2.ellipse(f, (x + 6, y + 20), (6, 14), 0, 0, 360, legs, -1)
    cv2.ellipse(f, (x, y), (17, 14), 0, 0, 360, shirt, -1)
    cv2.circle(f, (x, y - 10), 7, (35, 35, 40), -1)


def where(t):
    return 200 + 55 * t, 300 + 40 * np.sin(t)


with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "bay.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=9)
    wr.send(None)
    for i in range(FPS * SECS):
        t = i / FPS
        f = GROUND.copy()
        x, y = where(t)
        person(f, x - 75, y + 10, (200, 40, 40), (190, 160, 110))       # the RO, right behind, in red
        if t < 7.0:                                                      # then gone from the picture
            person(f, x, y, (225, 215, 220), (120, 85, 60))
        wr.send(np.ascontiguousarray(f))
    wr.close()
    x, y = where(3.0)
    box = ((x - 22) / W, (y - 20) / H, 44 / W, 58 / H)
    pts, _ = follow.follow(clip, 0.0, SECS - 0.1, box, 3.0)

err = [np.hypot(px * W - where(t)[0], py * H - (where(t)[1] + 8)) for t, px, py in pts if t < 6.9]
print(f"{len(pts)} samples, {pts[0][0]:.1f}-{pts[-1][0]:.1f} s, worst {max(err):.0f}px while in the picture")
assert pts[0][0] < 0.3 and max(err) < 30, "followed somebody or something else"
assert pts[-1][0] < 7.4, f"the shooter left at 7.0 s and was still being 'followed' at {pts[-1][0]:.1f} s"

# a second box fills the gap and leaves the rest alone
old = [(k / 24, .1, .1) for k in range(48)] + [(5 + k / 24, .1, .1) for k in range(48)]
new = [(2.2 + k / 24, .5, .5) for k in range(60)]
m = follow.merge(old, follow.BY, new)
assert m[0] == old[0] and m[-1] == old[-1] and all(q in m for q in new)
assert m == sorted(m) and follow.merge(old, "", new) == new
assert len(follow.breaks(old)) == 1

# the line stops at a gap: nothing is drawn across it, and the marker is not placed in it
tr = [(k / 24, 0.1 + 0.004 * k, 0.5) for k in range(48)] + [(4 + k / 24, 0.7 + 0.004 * k, 0.5) for k in range(48)]
assert trace_point_at(tr, 3.0, follow.GAP) is None and trace_point_at(tr, 3.0) is not None


def across(by):
    t = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
    t.trace, t.trace_by = tr, by
    img = QImage(960, 540, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    pr = Project(tracks=[t])
    draw_trace(p, Style(pr.theme if hasattr(pr, "theme") else Theme(), 1.0), QRectF(0, 0, 960, 540),
               t, 6.0, QColor(255, 200, 0), label_on=False)
    p.end()
    return QColor(img.pixel(480, 270)).lightness()


assert across("") > 60, "the test does not see a line that is there"
assert across(follow.BY) < 5, "a line was drawn across the gap"


def bridged(until, hole, shots=()):
    """Brightness along the line, for a run right with nothing seen for `hole` seconds from 2 s."""
    t = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
    t.trace = [(k / 24, 0.1 + 0.1 * k / 24, 0.5) for k in range(24 * 6) if not 2.0 < k / 24 < 2.0 + hole]
    t.trace_by = follow.BY
    t.set_shots(list(shots))
    img = QImage(1920, 1080, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    pr = Project(tracks=[t])
    draw_trace(p, Style(pr.theme, {}), QRectF(0, 0, 1920, 1080), t, until, QColor(255, 200, 0), label_on=False)
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(1080, 1920, 4)[:, :, :3].max(2).astype(int)
    return a[540, int((0.1 + 0.2) * 1920) + 20:int((0.1 + 0.1 * (2.0 + hole)) * 1920) - 20], a


short, _ = bridged(5.0, 0.8)
on = short > 120
print(f"0.8 s gap: {on.mean():.0%} of it drawn, in {int((np.diff(on.astype(int)) == 1).sum())} dashes")
assert 0.35 < on.mean() < 0.8 and (np.diff(on.astype(int)) == 1).sum() >= 3
assert bridged(5.0, 1.6)[0].max() < 5, "a long gap must stay a gap"
half, _ = bridged(2.4, 0.8)
assert half[:len(half) // 3].max() > 120 and half[-20:].max() < 5, "the dashes grow with the run"
_, a = bridged(5.0, 0.8, shots=(2.4, 5.5))
assert (a[540 - 13:540 - 7, 653 - 8:653 + 8] > 200).any(), "a shot fired in a bridged gap gets its dot"

t = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
t.trace_by = follow.BY
assert Project.from_json(Project(tracks=[t]).to_json()).tracks[0].trace_by == follow.BY
print("lost means a gap in the line, and a second box fills it")
