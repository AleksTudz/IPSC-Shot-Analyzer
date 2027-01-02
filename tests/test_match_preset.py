"""A match film's make-up, saved and used for the next match.  python tests/test_match_preset.py"""
import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QMessageBox

app = QApplication.instance() or QApplication([])
from ipsc import match_preset as P
from ipsc.match import Match, title_card
from ipsc.models import Project, Shooter, Track
from ipsc.transitions import Join
from ipsc.ui import match_window as W

root = tempfile.mkdtemp(prefix="ipsc-preset-")


def stage(n):
    p = os.path.join(root, f"{n}.ipsc.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(Project(stage_no=str(n), stage_name=f"Name {n}", tracks=[Track(shooter=Shooter("A", "B"))]).to_json())
    return p


def clip(name):
    p = os.path.join(root, name)
    open(p, "wb").write(b"x")
    return p


def picture(name):
    im = QImage(40, 20, QImage.Format_RGB32)
    im.fill(QColor("#345"))
    p = os.path.join(root, name)
    im.save(p)
    return p


song = clip("song.mp3")
m = Match(name="Smedjans X-mas", club="Exempel PK", date="2026-12-20", base_dir=root)
m.add_clip(clip("intro.mp4"))
for n in (1, 2, 3):
    m.add_stage(stage(n))
    if n == 2:
        m.add_clip(clip("lunch.mp4"))
m.add_clip(clip("outro.mp4"))
m.intro.enabled, m.intro.title, m.intro.subtitle = True, "SMEDJANS X-MAS 2026-12-20", "Filmed by me"
m.intro.image, m.intro.logos = picture("back.png"), [picture("logo.png"), picture("logo.png")]
m.audio.path, m.audio.gain = song, 0.5
m.export.preset, m.export.aspect, m.closing = "instagram", "9:16", Join(kind="dip")
stages = [e for e in m.entries if e.kind == "stage"]
stages[0].join = Join(kind="flash")
for e in stages[1:]:
    e.join, e.card.enabled, e.result = Join(kind="slide", ms=900), True, "none"
m.entries[-1].join = Join(kind="fade")
before = m.to_json()
P.save("Our matches", m, music=True)
assert m.to_json() == before, "the match itself isn't touched"
assert P.names() == ["Our matches"]
for name in ("back.png", "logo.png", "song.mp3"):
    os.remove(os.path.join(root, name))                     # the originals are gone by the next match

d = P.load("Our matches")
new = Match(name="Spring Cup", date="2027-04-10", base_dir=root)
P.apply(d, new)
assert [os.path.basename(e.path) for e in new.entries] == ["intro.mp4", "outro.mp4"], "not the one from the middle"
assert title_card(new).title == "Spring Cup 2027-04-10" and title_card(new).subtitle == "Filmed by me" and new.club == "Exempel PK"
assert all(os.path.exists(p) for p in [new.intro.image, new.audio.path, *new.intro.logos]), "kept with the preset"
assert (new.export.preset, new.export.aspect, new.closing.kind, new.audio.gain) == ("instagram", "9:16", "dip", 0.5)
for n in (11, 12, 13, 14, 15):
    new.add_stage(stage(n))
assert [e.number or "clip" for e in new.entries] == ["clip", "11", "12", "13", "14", "15", "clip"], "before the outro"
got = [(e.join.kind, e.card.enabled, e.result) for e in new.entries]
assert got == [("none", False, ""), ("flash", False, "")] + [("slide", True, "none")] * 4 + [("fade", False, "")], got
new.entries[2].join.ms = 50
assert new.entries[3].join.ms == 900, "each has its own"
assert Match.from_json(new.to_json(), root).state() == new.state(), "and it is kept in the match"
new.add_clip(clip("later.mp4"))
assert new.entries[-1].path.endswith("later.mp4"), "what you add yourself goes last, as always"

P.save("No music", m)
quiet = Match(base_dir=root)
quiet.audio.path, quiet.audio.gain = clip("other.mp3"), 0.2
P.apply(P.load("No music"), quiet)
assert quiet.audio.path.endswith("other.mp3") and quiet.audio.gain == 0.2 and quiet.intro.enabled, "the music is left as it is"
P.delete("No music")

# on a match that has stages already, and twice
old = Match(name="Old", base_dir=root)
for n in (1, 2, 3):
    old.add_stage(stage(n))
old.add_clip(clip("mine.mp4"))
P.save("With the middle", m, [e for e in m.entries if e.kind == "clip"])
for _ in range(2):
    P.apply(P.load("With the middle"), old)
    names = [os.path.basename(e.path).split(".")[0] for e in old.entries]
    assert names[:5] == ["intro", "1", "2", "lunch", "3"] and sorted(names[5:]) == ["mine", "outro"], names
late = Match(base_dir=root)
P.apply(P.load("With the middle"), late)
for n in (1, 2, 3, 4):
    late.add_stage(stage(n))
names = [os.path.basename(e.path).split(".")[0] for e in late.entries]
assert names == ["intro", "1", "2", "lunch", "3", "4", "outro"], names
print("saved, used, and the stages fall into place: OK")

plain = Match(base_dir=root)
plain.add_clip(clip("a.mp4"))
plain.add_stage(stage(1))
assert [e.kind for e in plain.entries] == ["clip", "stage"] and not plain.entries[1].join.on(), "without a preset, as before"

# a stage that takes a clip's place in the list doesn't get its trim boxes
w = W.MatchWindow()
w.m = Match.from_json(plain.to_json(), root)
w._refresh()
w.table.selectRow(0)
w.nudge(1)
assert w.table.item(0, 2).text() == "Stage" and w.table.cellWidget(0, 3) is None and w.table.cellWidget(1, 3) is not None

# the window
w = W.MatchWindow()
w.m = Match.from_json(m.to_json(), root)
w._refresh()
W.PresetDialog.exec = lambda self: (self.name.setText("From: the/window"), QDialog.Accepted)[1]
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
dlg = W.PresetDialog(w.m)
assert [c.isChecked() for c, _ in dlg.clips] == [True, False, True] and not dlg.music.isChecked()
w.save_preset()
assert "From the window" in P.names()
menu = QMenu()
w._fill_presets(menu)
assert [len(a.menu().actions()) for a in menu.actions() if a.menu()] == [3, 3, 3]
w.m = Match(name="Here", base_dir=root)
w.m.add_stage(stage(1))
w.use_preset("From the window")
assert w.m.intro.enabled and len(w.m.entries) == 3 and w.table.rowCount() == 3
w.undo()
assert not w.m.intro.enabled and len(w.m.entries) == 1, "one step back"
w.confirm_close = lambda: True
w.new_from_preset("Our matches")
assert w.m.name == "" and w.path == "" and len(w.m.entries) == 2
w.delete_preset("From the window")
assert "From the window" not in P.names() and os.path.exists(w.m.intro.image)
P.file_for("bad").write_text(json.dumps({"format": "other"}))
QMessageBox.critical = staticmethod(lambda *a, **k: shown.append(a[2]))
shown = []
w.use_preset("bad")
assert shown, "it says so"
w.grab().save(os.path.join(tempfile.gettempdir(), "preset.png"))
print("OK")
