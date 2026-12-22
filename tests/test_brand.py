"""S:t Eskils Skyttar get their own lettering and their gripen on the plate."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import brand, overlay as O
from ipsc.models import Project, Shooter, Track

# --- however it is typed ---------------------------------------------------
for yes in ("S:t Eskils Skyttar", "s:t eskils skyttar", "ST ESKILS SKYTTAR",
            "St Eskils Skyttar", "  S:t  Eskils   Skyttar  "):
    assert brand.is_eskils(yes), yes
for no in ("", "Eskilstuna PK", "S:t Eskils", "Eskils Skyttar", "S:t Eskils Skyttarna"):
    assert not brand.is_eskils(no), no

# --- the vectors render ----------------------------------------------------
mark = brand.wordmark(40, QColor(220, 210, 190))
grip = brand.gripen(60)
assert mark is not None and mark.width() > mark.height(), "the wordmark is a line of text"
assert grip is not None and 0.4 < grip.width() / grip.height() < 2.0, "the gripen is roughly square"
assert grip.height() == 60 and mark.height() == 40, "both come back at the height asked for"


def px(img):
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :].copy()


g = px(grip)
ink = g[..., 3] > 128
assert ink.any(), "the gripen must have some ink in it"
# The bird itself is white - it is black in the file, and would stay black without the
# inversion. Its thin outline is dark on purpose, so most of the ink is white, not all.
white = ink & (g[..., 0] > 200) & (g[..., 1] > 200) & (g[..., 2] > 200)
assert white.sum() > 0.55 * ink.sum(), \
    f"the gripen must be white, not the black it is drawn as ({white.sum()}/{ink.sum()})"


def plate(club):
    t = Track(video_path="x", shooter=Shooter("Aleks", "Tudzarovski", club=club, discipline="Optics"))
    pr = Project(stage_name="S", tracks=[t])
    sty = O.Style(pr.theme)

    class RC:
        def __init__(self):
            self.sty, self.track, self.color = sty, t, QColor(255, 182, 48)

    rc, el = RC(), O.Element(kind="name_plate", params={})
    w, h = O.el_name_plate(None, rc, el, 1.0)
    img = QImage(int(w) + 20, int(h) + 20, QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(20, 24, 30))
    p = QPainter(img)
    O.el_name_plate(p, rc, el, 1.0, 10, 10)
    p.end()
    return px(img), w, h


egg, we, he = plate("S:t Eskils Skyttar")
plain, wp, hp = plate("Göteborgs Pistolklubb")

# --- the gripen takes room in the name frame, so the plate is wider -------
assert we > wp, f"the gripen needs room beside the name: {we:.0f} vs {wp:.0f}"
assert abs(he - hp) < 0.01, "and the plate keeps its height"

# --- the club's own colours on the name box -------------------------------
# Deep sea blue inside, the gold kept as the edge, the name in white. An ordinary plate
# keeps the gold fill and its dark name, so the two are told apart by the box's middle.
def box_middle(a):
    """A strip through the middle of the name box, past the slanted ends."""
    return a[int(a.shape[0] * 0.38):int(a.shape[0] * 0.62), 60:200]


eb, pb = box_middle(egg), box_middle(plain)
blue = (eb[..., 0].astype(int) > eb[..., 2].astype(int) + 25)        # BGRA: blue beats red
gold = (pb[..., 2].astype(int) > pb[..., 0].astype(int) + 60)
assert blue.mean() > 0.3, f"the name box should be deep blue for them ({blue.mean():.0%})"
assert gold.mean() > 0.3, f"an ordinary name box stays gold ({gold.mean():.0%})"

white_name = (eb[..., 0] > 215) & (eb[..., 1] > 215) & (eb[..., 2] > 215)
assert white_name.sum() > 40, "their name is written in white"
dark_name = (pb[..., 0] < 70) & (pb[..., 1] < 70) & (pb[..., 2] < 70)
assert dark_name.sum() > 40, "an ordinary name stays dark on gold"

# the gold is still there, as the edge of the box
edge = egg[int(he * 0.1):int(he * 0.95), 10:int(we)]
assert ((edge[..., 2].astype(int) > edge[..., 0].astype(int) + 60).sum() > 100), \
    "the gold must survive as the outline of the box"

# --- the gripen is in the box, and it is white ----------------------------
tag = egg[int(he * 0.2):int(he * 0.8), :int(we)]
wm = (tag[..., 0] > 225) & (tag[..., 1] > 225) & (tag[..., 2] > 225)
assert wm.sum() > 80, "the gripen and the name should both be white in the box"

# --- a club that is not theirs still gets plain text ----------------------
assert brand.wordmark(0, QColor(255, 255, 255)) is None, "a silly size gives nothing, not a crash"
print("OK")
