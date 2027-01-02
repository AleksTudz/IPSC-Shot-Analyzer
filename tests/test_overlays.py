"""Overlays as files, one for each format, the shooters' folders, and result screens of your own.  python tests/test_overlays.py"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np                                                          # noqa: E402
from PySide6.QtCore import QRectF, Qt                                       # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter                          # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox                     # noqa: E402

app = QApplication.instance() or QApplication([])
from ipsc import export, overlays as O                                      # noqa: E402
from ipsc.media import FrameReader, probe                                   # noqa: E402
from ipsc.models import MODE_HUD, Project, Shooter, Track                   # noqa: E402
from ipsc.overlay import Composer, qimage_to_rgb                            # noqa: E402
from ipsc.roster import Roster, profile_from_shooter                        # noqa: E402
from ipsc.theme import Asset, Theme                                         # noqa: E402

tmp = Path(tempfile.mkdtemp())
video = str(Path(__file__).resolve().parent / "testdata" / "shooter1.mp4")


def stage(first="Anna", last="Berg"):
    t = Track(video_path=video, shooter=Shooter(first, last, alpha=9, charlie=3, discipline="Production"))
    t.beep_time = 1.0
    t.set_shots([1.4, 1.8, 2.2])
    pr = Project(mode=MODE_HUD, stage_name="The Long One", tracks=[t])
    pr.export.preroll, pr.export.end_hold, pr.export.end_out_ms = 0.2, 0.3, 0
    return pr


def design(path, w, h, holes):
    """A picture with dark panels in it, as somebody would draw one."""
    im = QImage(w, h, QImage.Format_ARGB32)
    im.fill(Qt.transparent)
    p = QPainter(im)
    for x, y, bw, bh in holes:
        p.fillRect(QRectF(x * w, y * h, bw * w, bh * h), QColor("#D6B25E"))
        p.fillRect(QRectF(x * w + 4, y * h + 4, bw * w - 8, bh * h - 8), QColor(10, 20, 30, 190))
    p.end()
    im.save(str(path))
    return path


# ---- a folder for each new shooter
r = Roster()
r.upsert(profile_from_shooter(Shooter("Anna", "Berg"), "IPSC"), {})
d = O.folder("Anna", "Berg")
assert d is not None and d.is_dir(), "made when the shooter is saved"
assert O.folder("Nobody", "Here") is None and O.folder("", "") is None
assert O.folder_name("A/..\\b:", "C?") == "A .. b C"
O.renamed(("Anna", "Berg"), ("Anna", "Lind"))
assert O.folder("Anna", "Berg") is None and O.folder("Anna", "Lind") is not None
O.renamed(("Anna", "Lind"), ("Anna", "Berg"))
d = O.folder("Anna", "Berg")
print("folders: OK")

# ---- files
pr = stage()
before = pr.to_json()
pr.theme.colors["shooter1"] = "#112233"
pic = Asset.from_file(str(design(tmp / "x.png", 64, 36, [])))
other = Asset.from_file(str(tmp / "x.png"))
pr.assets = {pic.id: pic, other.id: other}
pr.theme.elements.insert(0, O.design(pic.id))
up = O.for_shape(pr.theme, "9:16")
text = O.dumps(pr.theme, pr.assets, {"instagram": up})
b = O.loads(text)
assert b.theme.to_dict() == pr.theme.to_dict() and b.presets["instagram"].to_dict() == up.to_dict()
assert set(b.assets) == {pic.id}, "only the pictures that are used"
was = O.loads(json.dumps({"theme": pr.theme.to_dict(), "assets": {pic.id: pic.__dict__}}))
assert was.theme.to_dict() == pr.theme.to_dict() and pic.id in was.assets, "a theme from an older version"
newer = json.loads(text)
newer["theme"]["something_new"] = 1
newer["theme"]["elements"][0]["something_new"] = newer["theme"]["end"]["something_new"] = 1
assert O.loads(json.dumps(newer)).theme.to_dict() == pr.theme.to_dict(), "what this version doesn't know is left out"
for bad in ("[]", "{}", "nonsense", '{"theme": 3}'):
    try:
        O.loads(bad)
    except ValueError:
        continue
    raise AssertionError(bad)
pr.overlays["instagram"] = up
again = Project.from_json(pr.to_json())
assert again.to_json() == pr.to_json() and isinstance(again.overlays["instagram"], Theme)
old = json.loads(before)
for key in ("overlays", "overlay_file"):
    del old[key]
assert Project.from_json(json.dumps(old)).overlays == {}
print("files: OK")

# ---- which one is used
pr = stage()
assert O.which(pr, "youtube") == ("stage", None) and O.for_export(pr, "instagram") is pr, "nothing in the folder: as before"


def put(name, colour, preset="", canvas=""):
    t = O.for_shape(pr.theme, canvas) if canvas else copy.deepcopy(pr.theme)
    t.colors["shooter1"] = colour
    O.save(d / name, O.dumps(t, {}, preset=preset))


put("mine.json", "#111111")
assert O.which(pr, "youtube")[0] == "stage", "a stage that is there already keeps its own"
fresh = stage()
assert O.adopt(fresh, new=True) and fresh.theme.color("shooter1") == "#111111" and fresh.overlay_file == "mine.json"
assert O.which(fresh, "youtube")[0] == "stage" and O.for_export(fresh, "instagram") is fresh, "never one of the wrong shape"
put("insta.ipscoverlay.json", "#222222", "instagram", "9:16")
put("web.json", "#333333")
assert O.for_export(fresh, "instagram").theme.color("shooter1") == "#222222"
assert O.for_export(fresh, "web").theme.color("shooter1") == "#333333", "by the name of the file"
assert O.for_export(fresh, "youtube").theme.color("shooter1") == "#111111"
assert O.for_export(pr, "instagram").theme.color("shooter1") == "#222222", "an old stage has nothing for upright video"
assert fresh.theme.color("shooter1") == "#111111", "the stage itself isn't touched"
fresh.overlays["web"] = copy.deepcopy(pr.theme)
assert O.which(fresh, "web")[0] == "own"
(d / "broken.json").write_text("{")
(d / "notes.txt").write_text("hello")
design(d / "instagram.png", 1080, 1920, [])
os.utime(d / "instagram.png", (2e9, 2e9))
got = O.for_export(fresh, "instagram")
assert got.theme.canvas == "9:16" and got.theme.elements[0].kind == "design" and len(got.assets) == 1, "a picture is a design"
sh = stage("Bo", "Ek")
sh.overlay_file = "mine.json"
O.folder("Bo", "Ek", make=True)
assert not O.adopt(sh, new=False), "nothing in that folder"
print("picked by the format: OK")

# ---- the boxes in a design
want = [(0.05, 0.80, 0.25, 0.12), (0.40, 0.80, 0.20, 0.12), (0.72, 0.05, 0.22, 0.09)]
img = QImage(str(design(tmp / "d.png", 1920, 1080, want)))
found = O.boxes(img)
for q in want:
    assert any(max(abs(a - b) for a, b in zip(q, f)) < 0.02 for f in found), (q, found)
assert len(found) == 3 and O.boxes(QImage()) == []
print("boxes in a design: OK")

# ---- the editor
from ipsc.ui.overlay_editor import OverlayEditor                            # noqa: E402

QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
pr = stage()
info = [probe(video)]
ed = OverlayEditor(pr, [FrameReader(video)], info)
assert ed.use_design(str(tmp / "d.png")) and ed.fitting() and len(ed.design_boxes()) == 3
ed.preview.render_now()
clock = next(e for e in ed.theme.elements if e.kind == "clock")
eid, ridx, r0 = next(h for h in ed.preview.hits if h[0] == clock.id)
W, H = ed.preview.img.width(), ed.preview.img.height()
box = want[0]
at = QRectF((box[0] + box[2] / 2) * W - r0.width() / 2 + 9, (box[1] + box[3] / 2) * H - r0.height() / 2 - 5, r0.width(), r0.height())
ed.preview._into_box(dict(el=clock, at=at, origin=(0, 0), rw=W, rh=H))
ed.preview.render_now()
r1 = next(h[2] for h in ed.preview.hits if h[0] == clock.id)
q = QRectF(box[0] * W, box[1] * H, box[2] * W, box[3] * H)
assert q.adjusted(-2, -2, 2, 2).contains(r1) and abs(r1.center().x() - q.center().x()) < 3 and abs(r1.center().y() - q.center().y()) < 3
assert r1.width() > 0.7 * q.width() or r1.height() > 0.6 * q.height(), "as large as there is room for"

ed.add_format("instagram")
assert ed.cur == "instagram" and ed.theme.canvas == "9:16"
ed.preview.render_now()
assert ed.preview.img.height() > ed.preview.img.width(), "an upright one is edited on the upright picture"
ed.theme.colors["shooter1"] = "#ABCDEF"
ed.keep()
assert json.loads((d / "instagram.ipscoverlay.json").read_text(encoding="utf-8"))["preset"] == "instagram"
ed.show_format("")
ed.end_mode.setCurrentIndex(ed.end_mode.findData("free"))
assert ed.on_end() and {e.kind for e in ed.els} >= {"end_target", "end_rows", "end_stat"}
ed.preview.render_now()
target = next(e for e in ed.els if e.kind == "end_target")
assert any(h[0] == target.id for h in ed.preview.hits), "its pieces can be taken hold of"
target.x = 0.15
ed.select(target.id)
ed.remove_element()
assert not any(e.kind == "end_target" for e in ed.theme.end.elements)
ed.add_element("end_target")
for e in list(ed.els):
    ed.select(e.id)                                     # every piece has its settings
ed._take_apart()
ed.end_holes.setChecked(False)
ed.accept()
assert not ed.pr.export.holes and ed.pr.theme.end.mode == "free" and set(ed.pr.overlays) == {"instagram"}
assert ed.pr.export.aspect == "" and ed.pr.export.preset == pr.export.preset
ed2 = OverlayEditor(ed.pr, [FrameReader(video)], info)
assert ed2.read(str(d / "web.json")) and ed2.cur == "" and ed2.theme.color("shooter1") == "#333333" and "instagram" in ed2.sets
ed2.reject()
print("the editor: OK")

# ---- and what comes out
pr = ed.pr
comp = Composer(pr, info)
a, b_, c = comp.tau_range()
frame = FrameReader(video).frame_at(3.0)
free = qimage_to_rgb(comp.compose(b_ + 0.8, [frame], 0.5, force_end=True))
card = copy.deepcopy(pr)
card.theme.end.mode = "card"
std = qimage_to_rgb(Composer(card, info).compose(b_ + 0.8, [frame], 0.5, force_end=True))
assert np.abs(free.astype(int) - std).mean() < 1.0, "taken apart, it looks as it did"
for mode, show in (("none", True), ("card", False)):
    q = copy.deepcopy(pr)
    q.theme.end.mode, q.export.end_show = mode, show
    assert Composer(q, info).tau_range()[2] == b_, "the clip ends with the run"
q = copy.deepcopy(pr)
blue = QImage(160, 90, QImage.Format_RGB32)
blue.fill(QColor("#1040C0"))
blue.save(str(tmp / "blue.png"))
a_ = Asset.from_file(str(tmp / "blue.png"))
q.assets[a_.id] = a_
q.theme.end.mode, q.theme.end.image = "image", a_.id
px = qimage_to_rgb(Composer(q, info).compose(b_ + 1.0, [frame], 0.5, force_end=True))
assert np.abs(px.astype(int) - (16, 64, 192)).max() < 4, "only the picture"
when = copy.deepcopy(pr)
when.theme.elements = [next(e for e in when.theme.elements if e.kind == "clock")]
when.theme.elements[0].params["when"] = "before"
cw = Composer(when, info)
bare = copy.deepcopy(when)
bare.theme.elements[0].enabled = False
cb = Composer(bare, info)
same = lambda tau: np.array_equal(qimage_to_rgb(cw.compose(tau, [frame], 0.5)), qimage_to_rgb(cb.compose(tau, [frame], 0.5)))
assert not same(-0.05) and same(0.5) and same(1.4), "only before the beep"

pr.export.preset, pr.export.aspect, pr.export.max_height = "instagram", "9:16", 0
out = str(tmp / "up.mp4")
export.export_video(pr, out)
i = probe(out)
assert (i.width, i.height) == (1080, 1920)
up = O.for_export(pr)
cu = Composer(up, info)
assert cu.upright
mine = qimage_to_rgb(cu.compose(0.9, [FrameReader(video).frame_at(1.9)]))
got = FrameReader(out).frame_at(0.9 - cu.tau_range()[0])[:, :, ::-1]
assert np.abs(mine.astype(int) - got).mean() < 6, "the film has the upright overlay"
print("the result: OK")
print("OK")
