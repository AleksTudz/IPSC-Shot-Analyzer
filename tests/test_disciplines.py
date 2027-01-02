"""The disciplines of each sport, and that only their own divisions are offered.  python tests/test_disciplines.py"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication                  # noqa: E402

from ipsc import scoring                                    # noqa: E402
from ipsc.models import MODE_HUD                            # noqa: E402
from ipsc.ui.setup_dialog import SetupDialog                # noqa: E402

D = {name: ds for name, (_, ds) in scoring.DISCIPLINES["IPSC"].items()}
every = scoring.DIVISIONS["IPSC"]
assert len(every) == len(set(every)) == 31, "each division belongs to one discipline"
assert set(scoring.DISCIPLINES) == set(scoring.SPORTS)
for sport, kinds in scoring.DISCIPLINES.items():
    names = scoring.DIVISIONS[sport]
    assert len({scoring._plain(d) for d in names}) == len(names), sport
    for name, (front, ds) in kinds.items():
        assert ds and all(d.startswith(front) and scoring.discipline_of(sport, d) == name for d in ds), (sport, name)
assert scoring.discipline_of("SRA", "Sniper") == "" and scoring.discipline_of("IDPA", "Limited") == ""     # older lists
assert scoring.same_in("DMR", "7.62", "5.56 SA LPVO") == "7.62 SA LPVO"
assert scoring.same_in("USPSA", "Rifle, Shotgun & Multigun", "Limited") == "Multigun Limited"
# names that older versions saved
for old, name in (("Mini Rifle", "Mini Rifle"), ("Rifle Semi-Auto Open", "Rifle"), ("PCC Iron", "PCC"), ("Revolver", "Handgun"),
                  ("Shotgun something else", "Shotgun"), ("my own", ""), ("", "")):
    assert scoring.discipline_of("IPSC", old) == name, old
assert scoring.same_in("IPSC", "Shotgun", "Standard") == "Shotgun Standard"
assert scoring.same_in("IPSC", "Handgun", "Shotgun Open") == "Open"
assert scoring.same_in("IPSC", "PCC", "Production") == ""

# what a match's results call it
def f(division, others, current="", sport="IPSC"):
    return scoring.from_results(sport, division, others, current)


assert f("Open", ["Tactical"], sport="USPSA") == "Multigun Open"
assert f("Open", ["PCC", "Carry Optics"], sport="USPSA") == "Open"
assert f("Open", ["Modified", "Standard"]) == "Shotgun Open"
assert f("Open", ["Production", "Standard"], "Shotgun") == "Open"
assert f("Open", ["Open", "Standard"]) == "Open"                       # fits several: the one that is chosen
assert f("Open", ["Open", "Standard"], "Shotgun") == "Shotgun Open"
assert f("Semi Auto Open", []) == "Rifle Semi-Auto Open"
assert f("Optics", ["Iron"]) == "PCC Optics"
assert f("PCC Optics", ["Open", "Production"]) == "PCC Optics"
assert f("Open", ["PCC Optics", "Production"], "Shotgun") == "Open"
assert f("Something", ["Open"]) == "Something"
print("the divisions, and what results call them: OK")

app = QApplication.instance() or QApplication([])
video = Path(tempfile.mkdtemp()) / "a.mp4"
video.write_bytes(b"x")


def choose(s, name):
    s.kind.setCurrentIndex(s.kind.findData(name))
    s._kind_chosen()


def listed(s):
    return [s.disc.itemText(i) for i in range(s.disc.count())]


d = SetupDialog()
d.mode.setCurrentIndex(d.mode.findData(MODE_HUD))
d.sport.setCurrentText("IPSC")
s = d.f1
assert not s.kind.isHidden() and s.kind.currentData() == "Handgun" and listed(s) == D["Handgun"]
s.disc.setCurrentText("Standard")
choose(s, "Shotgun")
assert s.disc.currentText() == "Shotgun Standard", "the one of the same kind"
choose(s, "Handgun")
for name in D:
    choose(s, name)
    assert listed(s) == D[name] and s.disc.currentText() in D[name], name
choose(s, "Shotgun")
s.disc.setCurrentText("Shotgun Modified")
choose(s, "Handgun")
assert s.disc.currentText() == "Standard", "the one chosen before"
choose(s, "Shotgun")
assert s.disc.currentText() == "Shotgun Modified"
d.sport.setCurrentText("USPSA")
assert s.disc.currentText() == "Open", "USPSA has no Shotgun Modified"
for sport, kinds in scoring.DISCIPLINES.items():
    d.sport.setCurrentText(sport)
    assert [s.kind.itemData(i) for i in range(s.kind.count())] == list(kinds), sport
    assert s.disc.currentText() in scoring.DIVISIONS[sport], sport
    for name, (_, ds) in kinds.items():
        choose(s, name)
        assert listed(s) == ds and s.disc.currentText() in ds, (sport, name)
d.sport.setCurrentText("SRA")
s.disc.setCurrentText("Military")
d.sport.setCurrentText("IPSC")
d.sport.setCurrentText("SRA")
assert s.disc.currentText() == "Military" and s.kind.currentData() == "SRA", "changing back brings it back"
d.sport.setCurrentText("IPSC")
print("only the divisions of the discipline: OK")

# saved for the shooter, one for each
s.video.setText(str(video))
s.first.setText("Anna"), s.last.setText("Berg")
choose(s, "Shotgun")
s.disc.setCurrentText("Shotgun Modified")
s.remember.setChecked(True)
d._ok() if hasattr(d, "_ok") else d.accept()
assert d.roster.find("anna berg").by_discipline == {"Shotgun": "Shotgun Modified"}
d2 = SetupDialog()
d2.sport.setCurrentText("IPSC")
s = d2.f1
s.load_profile(d2.roster.find("anna berg"))
assert s.kind.currentData() == "Shotgun" and s.disc.currentText() == "Shotgun Modified" and listed(s) == D["Shotgun"]
choose(s, "Handgun")
s.disc.setCurrentText("Production")
s.video.setText(str(video))
d2._ok() if hasattr(d2, "_ok") else d2.accept()
assert d2.roster.find("anna berg").by_discipline == {"Shotgun": "Shotgun Modified", "Handgun": "Production"}
d3 = SetupDialog()
d3.sport.setCurrentText("IPSC")
s = d3.f1
s.load_profile(d3.roster.find("anna berg"))
choose(s, "Shotgun")
assert s.disc.currentText() == "Shotgun Modified", "what the shooter uses there"
print("a saved shooter has one for each: OK")

row = SimpleNamespace(first_name="Anna", last_name="Berg", division="Standard", power_factor="", points=50.0, time=10.0, hit_factor=5.0)
choose(s, "Handgun")
s.apply_ssi_public(None, SimpleNamespace(number=1, name="One"), row, [row, SimpleNamespace(**{**vars(row), "division": "Standard Manual"})])
assert s.kind.currentData() == "Shotgun" and s.disc.currentText() == "Shotgun Standard"

# a stage saved with a division that is no longer listed keeps it
from ipsc.models import Project, Shooter, Track             # noqa: E402

pr = Project(mode=MODE_HUD, sport="SRA", tracks=[Track(video_path=str(video), shooter=Shooter(first_name="A", last_name="C", discipline="Sniper"))])
d4 = SetupDialog(pr)
assert d4.f1.disc.currentText() == "Sniper" and d4.f1.kind.currentData() == "SRA"
d4._ok()
assert d4.project.tracks[0].shooter.discipline == "Sniper"
print("OK")
