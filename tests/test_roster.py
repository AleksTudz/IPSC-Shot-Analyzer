"""Saved shooters: details are remembered between stages, hits are not.  python tests/test_roster.py"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()          # private data folder for the test
os.environ["APPDATA"] = os.environ["XDG_DATA_HOME"]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt                               # noqa: E402
from PySide6.QtGui import QColor, QImage                    # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox     # noqa: E402

from ipsc.models import MODE_HUD, MODE_SBS                  # noqa: E402
from ipsc.roster import Roster                              # noqa: E402
from ipsc.ui.setup_dialog import SetupDialog                # noqa: E402

app = QApplication.instance() or QApplication([])
tmp = Path(tempfile.mkdtemp())
video = tmp / "stage.mp4"
video.write_bytes(b"x")                                     # only needs to exist for the dialog
logos = []
for name, col in (("club", "#1d5fa8"), ("sponsor_a", "#c0392b"), ("sponsor_b", "#27ae60")):
    img = QImage(80, 40, QImage.Format_RGB32)
    img.fill(QColor(col))
    img.save(str(tmp / f"{name}.png"))
    logos.append(str(tmp / f"{name}.png"))

# ---- stage 1: type everything in ---------------------------------------------------
d = SetupDialog()
assert d.f1.saved.count() == 1, "list should start empty"
d.mode.setCurrentIndex(d.mode.findData(MODE_HUD))
d.sport.setCurrentText("USPSA")
f = d.f1
f.video.setText(str(video))
f.first.setText("Johan")
f.last.setText("Andersson")
f.club.setText("Stockholms PK")
f.disc.setCurrentText("Carry Optics")
f.cls.setCurrentText("B")
f.pf.setCurrentText("Minor")
ids = f._add_files(logos)
f.club_logo_cb.setCurrentIndex(f.club_logo_cb.findData(ids[0]))
for i in range(f.sponsors.count()):
    it = f.sponsors.item(i)
    it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in ids[1:] else Qt.Unchecked)
f.spins["alpha"].setValue(14)
f.spins["charlie"].setValue(4)
d._ok()
from PySide6.QtWidgets import QDialog
assert d.result() == QDialog.Accepted

r = Roster()
assert len(r.profiles) == 1, r.profiles
p = r.profiles[0]
assert (p.club, p.divisions, p.classifications) == ("Stockholms PK", {"USPSA": "Carry Optics"}, {"USPSA": "B"}), p
assert len(r.assets) == 3 and set(p.sponsor_ids) == set(ids[1:]), "logos must be stored with the shooter"
print("stage 1 saved:", p.label, p.divisions, f"{len(r.assets)} logos")

# ---- stage 2: new stage starts with the same shooter, sport and type ----------------
d2 = SetupDialog()
g = d2.f1
assert d2.sport.currentText() == "USPSA" and d2.mode.currentData() == MODE_HUD
assert (g.first.text(), g.last.text(), g.club.text()) == ("Johan", "Andersson", "Stockholms PK")
assert g.display.text() == "J. Andersson" and g.disc.currentText() == "Carry Optics" and g.cls.currentText() == "B"
assert g.spins["alpha"].value() == 0 and g.spins["charlie"].value() == 0, "hits must not carry over"
assert g.club_logo_cb.currentData() == ids[0]
checked = {g.sponsors.item(i).data(Qt.UserRole) for i in range(g.sponsors.count())
           if g.sponsors.item(i).checkState() == Qt.Checked}
assert checked == set(ids[1:]) and set(ids) <= set(d2.project.assets), "logos must come back into the new stage"
print("stage 2 prefilled: name, club, division, class, logos, sponsors - hits empty")

# division is remembered per sport: switch to IPSC, pick a division, save -> USPSA one kept
d2.sport.setCurrentText("IPSC")
g.video.setText(str(video))
g.disc.setCurrentText("Production Optics")
d2._ok()
p = Roster().profiles[0]
assert p.divisions == {"USPSA": "Carry Optics", "IPSC": "Production Optics"}, p.divisions
print("divisions per sport:", p.divisions)

# ---- side by side: second shooter typed in, then both picked from the list ----------
d3 = SetupDialog()
d3.mode.setCurrentIndex(d3.mode.findData(MODE_SBS))
h = d3.f2
h.video.setText(str(video))
d3.f1.video.setText(str(video))
h.first.setText("Anna")
h.last.setText("Berg")
h.club.setText("Göteborgs SK")
d3._ok()
r = Roster()
assert sorted(p.label for p in r.profiles) == ["Anna Berg – Göteborgs SK", "Johan Andersson – Stockholms PK"]

d4 = SetupDialog()
assert d4.mode.currentData() == MODE_SBS and d4.f2.first.text() == "Anna"
d4.f1.saved.setCurrentIndex(d4.f1.saved.findData("anna berg"))
d4.f1._pick_saved()
assert d4.f1.first.text() == "Anna" and d4.f1.club.text() == "Göteborgs SK" and d4.f1.club_logo_cb.currentData() == ""
print("picked from list:", [d4.f1.saved.itemText(i) for i in range(d4.f1.saved.count())])

# ---- delete ---------------------------------------------------------------------------
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
d4.f1._delete_saved()
assert [p.key for p in Roster().profiles] == ["johan andersson"]
assert len(Roster().assets) == 3
assert d4.f2.saved.findData("anna berg") == -1, "both lists update"
print("deleted Anna; images of remaining shooters kept")

# editing a stage that already exists does not overwrite its shooters with the last ones
d4.f1.apply()
d5 = SetupDialog(d4.project)
assert d5.f1.first.text() == "Anna"
print("OK")
