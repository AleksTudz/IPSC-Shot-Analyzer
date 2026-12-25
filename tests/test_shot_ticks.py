"""Every shot leaves a tick on the timeline, with a short burst over it as it is fired."""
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

SHOTS = [1.0, 2.0, 4.0, 4.15]
X, Y = 20.0, 100.0


def bar(tau, **params):
    """The timeline by itself, on black."""
    t = Track(video_path="x.mp4", shooter=Shooter("A", "B"))
    t.beep_time = 0.0
    t.set_shots(SHOTS)
    pr = Project(tracks=[t])
    el = next(e for e in pr.theme.elements if e.kind == "shot_timeline")
    el.params.update(params)
    img = QImage(1920, 200, QImage.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    rc = overlay.RC(overlay.Style(pr.theme, pr.assets), t, 0, tau, "IPSC", "S", 250, QRectF(0, 0, 1920, 1080))
    p = QPainter(img)
    overlay.el_shot_timeline(p, rc, el, 1.0, X, Y)
    p.end()
    return np.frombuffer(img.constBits(), np.uint8).reshape(200, 1920, 4)[:, :, :3].astype(int).copy()


def ticks(img):
    """How many separate white strokes cross the top edge of the coloured bar, above the fill."""
    row = img[int(Y + 28 * 0.22)].min(1) > 200
    return int((np.diff(row.astype(int)) == 1).sum())


def rays(img):
    """Bright pixels above the bar, clear of the tallest tick and the playhead."""
    return int((img[int(Y) - 32:int(Y) - 9].min(2) > 150).sum())


for tau, n in ((0.5, 0), (1.5, 1), (3.0, 2), (4.1, 3), (6.0, 4)):
    got = ticks(bar(tau))
    print(f"{tau:.1f} s: {got} ticks for {n} shots")
    assert got == n

calm, hit = rays(bar(3.0)), rays(bar(2.06))
print(f"bright pixels over the bar: {hit} as a shot is fired, {calm} between shots")
assert calm == 0 and hit > 40
assert rays(bar(2.06, burst=False)) == 0, "switched off means off"
assert rays(bar(2.0 + overlay.BURST_MS / 1000 + 0.02)) == 0, "the burst must be over in time"
# 0.15 s apart: the second shot must not cut the first one's burst short
assert rays(bar(4.17)) > rays(bar(4.17 - 0.15)) * 1.1, "each shot of a pair gets its own burst"

a, b = bar(6.0), bar(6.0, fill="shooter")
mid = int(Y + 14)
assert len({tuple(q) for q in b[mid, 150:600:5]}) < len({tuple(q) for q in a[mid, 150:1200:5]})
print("a tick for every shot, and a burst over it while it is fresh")
