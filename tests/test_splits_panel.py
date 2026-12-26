"""The splits panel holds its place: same box from the first frame to the last."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import overlay as O
from ipsc.models import Project, Shooter, Track

pr = Project(stage_name="S", tracks=[Track(video_path="x", shooter=Shooter("A", "B"))])
sty = O.Style(pr.theme)
el = O.Element(kind="splits_list", params={"rows": 10})


class St:
    """Just enough of the run state for this element."""
    def __init__(self, splits):
        self.splits = list(splits)
        self.median = float(np.median(splits)) if splits else 0.0
        self.fired = [0.0] * (len(splits) + 1)
        self.last = None          # no shot just now, so no pulse
        self.tau = 5.0


class RC:
    from ipsc.models import Track as _T
    track = _T()
    def __init__(self, st):
        self.sty, self.st = sty, st
        self.color = sty.col("text")
        self.pulse_ms = 220
        self.split_anim = ("none", 1.0)


# --- the box is the same size with no splits, one split, or ten -----------
sizes = []
for splits in ([], [0.31], [0.31, 0.44], [0.3] * 5, [0.3] * 10, [0.3] * 25):
    w, h = O.el_splits_list(None, RC(St(splits)), el, 1.0)
    sizes.append((round(w, 3), round(h, 3)))
assert len(set(sizes)) == 1, f"the panel must not resize as splits arrive: {sizes}"

# more splits than rows must not make it grow either
assert sizes[0][1] > 300, f"ten rows should be a tall panel, got {sizes[0][1]}"


def render(splits):
    img = QImage(300, 500, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    O.el_splits_list(p, RC(St(splits)), el, 1.0, 10, 10)
    p.end()
    b = img.constBits()
    a = np.frombuffer(b, dtype=np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return a[:, :img.width(), :].copy()      # the view dies with the image


# --- it is drawn before any split exists, which is what stopped it popping in
empty = render([])
assert int((empty[..., 3] > 0).sum()) > 2000, \
    "the panel must be on screen from the start, not appear at the first split"

# --- and the panel's own chrome does not move when splits arrive ----------
one, many = render([0.31]), render([0.28, 0.33, 0.41, 0.36])


def chrome(img):
    """Rows that have panel pixels - the outline of the box itself."""
    return (img[..., 3] > 0).sum(axis=1) > 0


assert np.array_equal(chrome(empty), chrome(one)) and np.array_equal(chrome(one), chrome(many)), \
    "the panel's outline must stay in exactly the same place as splits come in"

# --- the splits themselves do appear inside it ----------------------------
# The panel's background is opaque either way, so the splits show up as a change of
# colour inside it rather than as new pixels: counting alpha would compare nothing.
changed_one = int((np.abs(one[..., :3].astype(int) - empty[..., :3].astype(int)).sum(axis=2) > 12).sum())
changed_many = int((np.abs(many[..., :3].astype(int) - empty[..., :3].astype(int)).sum(axis=2) > 12).sum())
assert changed_one > 60, f"one split should be drawn in the panel ({changed_one} px)"
assert changed_many > changed_one, \
    f"four splits should fill more of it than one ({changed_many} vs {changed_one})"
# --- and it holds still in a real composed frame, not just on paper ------
# The sizing check above is of the element alone; this is what actually gets exported, with
# the layout engine placing it and the rest of the overlay around it.
from ipsc.media import FrameReader, probe
from ipsc.models import Project as _P, Shooter as _S, Track as _T
from ipsc.overlay import Composer

_src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata", "shooter1.mp4")
_t = _T(video_path=_src, shooter=_S("A", "B"))
_t.beep_time = 1.0
_t.set_shots([1.5, 1.9, 2.4, 2.9, 3.3])
_pr = _P(stage_name="S", tracks=[_t])
_c = Composer(_pr, [probe(_src)])
_r = FrameReader(_src)


def _panel_rows(tau):
    """The rows the splits panel's dark box covers, down the left of the frame."""
    im = _c.compose(tau, [_r.frame_at(_c.src_time(0, tau))])
    bb = im.convertToFormat(QImage.Format_ARGB32)
    arr = np.frombuffer(bb.constBits(), dtype=np.uint8).reshape(bb.height(), bb.bytesPerLine() // 4, 4)
    left = arr[:, int(bb.width() * 0.02):int(bb.width() * 0.14), :3].copy()
    dark = (left.max(axis=2) < 70) & (left.max(axis=2) > 5)
    ys = np.where(dark.any(axis=1))[0]
    return (int(ys.min()), int(ys.max())) if len(ys) else None


boxes = [_panel_rows(tau) for tau in (-0.5, 0.2, 0.8, 1.4, 2.0, 2.6)]
assert all(b is not None for b in boxes), f"the panel should be on screen throughout: {boxes}"
tops = [b[0] for b in boxes]
bots = [b[1] for b in boxes]
assert max(tops) - min(tops) <= 2 and max(bots) - min(bots) <= 2, \
    f"the panel must not move or resize as shots are fired: {boxes}"
print("OK")
