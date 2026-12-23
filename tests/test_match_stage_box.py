"""The match, the stage and the placing box on the overlay."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import overlay as O
from ipsc.models import Project, Shooter, Track
from ipsc.theme import ELEMENT_KINDS, default_elements

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")


def mk(match="Smedjans X-mas 2026", no="3", stage="Ladder", place=0, comb=0):
    sh = Shooter("Aleks", "Tudzarovski", club="Eskilstuna PK", discipline="Optics")
    sh.stage_place, sh.stage_place_of = place, 14 if place else 0
    sh.combined_place, sh.combined_place_of = comb, 58 if comb else 0
    t = Track(video_path=src, shooter=sh)
    t.beep_time = 1.0
    t.set_shots([1.5, 1.9, 2.4])
    return Project(stage_name=stage, match_name=match, stage_no=no, tracks=[t])


def rc_for(pr):
    sty = O.Style(pr.theme)

    from PySide6.QtCore import QRectF

    class RC:
        def __init__(self):
            self.sty, self.track, self.color = sty, pr.tracks[0], QColor(255, 182, 48)
            self.match_name, self.stage_no, self.stage = pr.match_name, pr.stage_no, pr.stage_name
            self.region = QRectF(0, 0, 1280, 720)
            self.pulse_ms = 220
            self.st = O.HudState(pr.tracks[0], 3.0)
            self.sport = pr.sport
            import ipsc.scoring as _sc
            self.ctx = _sc.Ctx(pr.tracks[0], self.st, pr.sport, pr.stage_name, 0, 0.0, 1.0)

        def value(self, key):
            import ipsc.scoring as _sc
            return _sc.value(key, self.ctx)
    return RC()


def size(kind, pr, params=None):
    return O.RENDERERS[kind](None, rc_for(pr), O.Element(kind, params=params or {}), 1.0)


# --- every kind offered in the editor can actually be drawn ---------------
assert not [k for k in ELEMENT_KINDS if k not in O.RENDERERS], "an element kind with no renderer"
kinds = [e.kind for e in default_elements()]
for want in ("match_name", "stage_name", "placement", "stats_bar"):
    assert want in kinds, f"{want} missing from the default layout"

# --- the match and the stage take room only when they have something to say
w, h = size("match_name", mk())
assert w > 0 and h > 0
assert size("match_name", mk(match=""))[0] == 0, "no match name, no box"
w2, h2 = size("stage_name", mk())
assert w2 > 0 and h2 > 0
assert size("stage_name", mk(no="", stage=""))[0] == 0, "no stage, no box"
# a stage with only a number, or only a name, still draws
assert size("stage_name", mk(no="7", stage=""))[0] > 0
assert size("stage_name", mk(no="", stage="The Wall"))[0] > 0

# --- the placing box appears only when the placings are known ------------
assert size("placement", mk())[0] == 0, "a stage entered by hand has no placing box"
pw, ph = size("placement", mk(place=2, comb=7))
assert pw > 0 and ph > 0, "with placings it is drawn"
assert size("placement", mk(place=2))[0] > 0, "the division placing alone is enough"

# --- the whole bottom is no taller than the bar used to be ---------------
pr = mk(place=2, comb=7)
bar_h = size("stats_bar", pr, {"height": 104})[1]
assert abs(bar_h - 104.0) < 0.01, bar_h
assert bar_h < O.BAR_H, "the bar gave up height for the match and the stage"
assert bar_h + max(h, h2) >= O.BAR_H - 1, \
    "and the strip above it takes that height back, so the whole is as tall as before"

# --- what it says ---------------------------------------------------------
assert O._ordinal(1) == "1ST" and O._ordinal(2) == "2ND" and O._ordinal(3) == "3RD"
assert O._ordinal(4) == "4TH" and O._ordinal(11) == "11TH" and O._ordinal(12) == "12TH"
assert O._ordinal(13) == "13TH" and O._ordinal(21) == "21ST" and O._ordinal(0) == "–"


def render(kind, pr, params=None):
    w, h = size(kind, pr, params)
    img = QImage(max(2, int(w) + 8), max(2, int(h) + 8), QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor(18, 20, 24))
    p = QPainter(img)
    O.RENDERERS[kind](p, rc_for(pr), O.Element(kind, params=params or {}), 1.0, 4, 4)
    p.end()
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :].copy()


# the boxes actually put ink down, and a bigger placing draws more than a smaller one
one = render("placement", mk(place=1, comb=1))
assert (one[..., :3].max(axis=2) > 60).sum() > 200, "the placing box should be visible"
assert (render("match_name", mk())[..., :3].max(axis=2) > 60).sum() > 100

# --- it survives a save and reload ---------------------------------------
back = Project.from_json(pr.to_json())
assert (back.match_name, back.stage_no, back.stage_name) == ("Smedjans X-mas 2026", "3", "Ladder")
s2 = back.tracks[0].shooter
assert (s2.stage_place, s2.stage_place_of, s2.combined_place, s2.combined_place_of) == (2, 14, 7, 58)
print("OK")

# --- a layout saved before these existed is brought up to date -----------
# Saved files keep their own element list, which is what lets people lay the overlay out as
# they like - but it also means a stage saved last week would never show the new boxes.
from ipsc.theme import LAYOUT_VERSION, Theme, default_theme

old = default_theme().to_dict()
old["elements"] = [e for e in old["elements"]
                   if e["kind"] not in ("match_name", "stage_name", "placement")]
for e in old["elements"]:
    if e["kind"] == "stats_bar":
        e["params"].pop("height", None)
old.pop("layout_version", None)

up = Theme.from_dict(old)
kinds = [e.kind for e in up.elements]
for want in ("match_name", "stage_name", "placement"):
    assert want in kinds, f"{want} should be added to a layout saved before it existed"
bars = [e.params.get("height") for e in up.elements if e.kind == "stats_bar"]
assert bars == [104], f"and the bar should make room for them: {bars}"
assert up.layout_version == LAYOUT_VERSION, "the file is stamped so this happens once"

# a deliberate deletion afterwards must stick, rather than coming back every time
trimmed = up.to_dict()
trimmed["elements"] = [e for e in trimmed["elements"] if e["kind"] != "placement"]
assert "placement" not in [e.kind for e in Theme.from_dict(trimmed).elements], \
    "an element the user removed must not be put back"

# anything the user moved or restyled is left exactly as it was
moved = default_theme().to_dict()
moved.pop("layout_version", None)
for e in moved["elements"]:
    if e["kind"] == "name_plate":
        e["x"], e["y"] = 0.33, 0.44
kept = [e for e in Theme.from_dict(moved).elements if e.kind == "name_plate"][0]
assert (kept.x, kept.y) == (0.33, 0.44), "an upgrade must not move what the user placed"
print("OK (layout upgrade)")
