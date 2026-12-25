"""The trace starts at the beep, and side-by-side effects land on the shooter in the picture."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import intro, overlay  # noqa: E402
from ipsc.media import VideoInfo  # noqa: E402
from ipsc.models import MODE_SBS, Project, Shooter, Track  # noqa: E402

W, H = 1920, 1080


def track(beep=3.0):
    t = Track(video_path="x.mp4", shooter=Shooter("A", "B"), trace_size=0.1)
    t.trace = [(k / 24, 0.1 + 0.1 * k / 24, 0.6) for k in range(24 * 7)]
    t.trace_stops = [(0.0, 1.0, 0.1, 0.6)]
    t.beep_time = beep
    return t


def drawn(at, beep=3.0, label=False, offset=0.0):
    img = QImage(W, H, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    pr = Project(tracks=[track(beep)])
    overlay.draw_trace(p, overlay.Style(pr.theme, {}), QRectF(0, 0, W, H), pr.tracks[0], at, QColor(255, 200, 0),
                       label_on=label, offset_t=offset)
    p.end()
    a = np.frombuffer(img.constBits(), np.uint8).reshape(H, W, 4)[:, :, :3].max(2) > 60
    return a, np.nonzero(a.any(0))[0]


assert not drawn(2.0)[0].any(), "nothing of the trace before the beep"
assert drawn(2.0, label=True)[0].any(), "but the name tag is there"
x = drawn(5.0)[1]
print(f"at 5 s the line runs from x={x[0] / W:.2f} to {x[-1] / W:.2f}; the shooter was at 0.40 at the beep")
assert abs(x[0] / W - 0.40) < 0.015 and abs(x[-1] / W - 0.60) < 0.015
assert drawn(2.0, beep=None)[0].any(), "with no beep set there is nothing to wait for"
x = drawn(7.0, offset=2.0)[1]                    # the other shooter's path, on this one's clock
assert abs(x[0] / W - 0.40) < 0.015

# --- side by side: two wide clips in tall halves, so there is space above and below them ---
seen = []
intro.draw_marker_intro = lambda p, sty, reg, cx, cy, body, *a: seen.append((cx, cy, body))
overlay.intro_fx.draw_marker_intro = intro.draw_marker_intro
info = VideoInfo(**{**{f: 0 for f in VideoInfo.__dataclass_fields__}, "path": "x.mp4", "width": 1920,
                    "height": 1080, "fps": 24.0, "frames": 400})
pr = Project(mode=MODE_SBS, tracks=[track(), track()])
for t in pr.tracks:
    t.set_shots([5.0])
c = overlay.Composer(pr, [info, info])
lo = c.tau_range()[0]
c.compose(lo + 0.3, [np.zeros((1080, 1920, 3), np.uint8)] * 2)
for i, (cx, cy, body) in enumerate(seen):
    r = c.panels[i]
    q = overlay.trace_point_at(pr.tracks[i].trace, c.src_time(i, lo + 0.3))
    want = r.left() + q[0] * r.width(), r.top() + q[1] * r.height()
    print(f"shooter {i + 1}: effect at ({cx:.0f}, {cy:.0f}), shooter at ({want[0]:.0f}, {want[1]:.0f})")
    assert abs(cx - want[0]) < 2 and abs(cy - want[1]) < 2, "the effect is not on the shooter"
    assert abs(body - 0.1 * r.height()) < 1, "and it is not their size in the picture"
assert len(seen) == 2
print("starts at the beep, and lands where the shooter is")
