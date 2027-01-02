"""The DMR fields in the setup dialog and the scoring panel."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.models import Project, Shooter, Track
from ipsc.ui.score_panel import ScorePanel
from ipsc.ui.setup_dialog import SetupDialog

# --- the stage's time limit and factor show only for DMR ------------------
pr = Project(sport="IPSC", tracks=[Track(shooter=Shooter("A", "B")), Track(shooter=Shooter())])
d = SetupDialog(pr, None)
assert not d.dmr_row_w.isVisibleTo(d), "the time factor is meaningless outside DMR"
d.sport.setCurrentText("DMR")
assert d.dmr_row_w.isVisibleTo(d), "choosing DMR reveals it"
d.dmr_limit.setValue(30.0)
d.dmr_factor.setValue(0.8)
divs = []
for k in range(d.f1.kind.count()):                          # the divisions are listed a group at a time
    d.f1.kind.setCurrentIndex(k)
    d.f1._kind_chosen()
    divs += [d.f1.disc.itemText(i) for i in range(d.f1.disc.count())]
for want in ("SA Open", "Bolt Open", "5.56 SA LPVO"):
    assert want in divs, f"{want} must be selectable - it appears in real match results"
assert any(x.startswith("SR ") for x in divs), "Service Rifle (MIL/LEO) must be selectable"

# --- the panel swaps its fields with the sport ----------------------------
sh = Shooter("Johan", "Andersson")
sh.dmr_hits, sh.dmr_no_shoots, sh.dmr_excess, sh.dmr_all_hit = 20, 1, 0, True
sh.official_time = 18.0
tr = Track(video_path="x", shooter=sh)
tr.beep_time = 0.0
tr.set_shots([0.8 + 0.5 * k for k in range(20)])
proj = Project(sport="DMR", dmr_time_limit=30.0, dmr_time_factor=1.0, tracks=[tr])

p = ScorePanel()
p.set_project(proj)
p.set_tracks([tr], "DMR")
assert p.dmr_box.isVisibleTo(p), "DMR gets its own fields"
assert not p.hf_box.isVisibleTo(p) and not p.idpa_box.isVisibleTo(p)
assert p.spins["dmr_hits"].value() == 20 and p.spins["dmr_no_shoots"].value() == 1
assert "dmr_deductions" in p.spins, "DMR results have a Deductions column"
assert p.dmr_clean.isChecked()
txt = p.result.text()
assert "31.00" in txt, f"20 hits - 1 no-shoot + 12 s left = 31 points; got {txt!r}"
assert "par-time" in txt, "the panel should say par-time, the way results do"

# a stage that was not clean loses the factor, and the panel says why
p.dmr_clean.setChecked(False)
assert "19.00" in p.result.text() and "not all targets hit" in p.result.text()
p.dmr_clean.setChecked(True)
p.spins["dmr_excess"].setValue(2)
assert "over the round limit" in p.result.text(), "excess rounds forfeit the factor"

# switching sports swaps the fields back
p.set_tracks([tr], "IPSC")
assert p.hf_box.isVisibleTo(p) and not p.dmr_box.isVisibleTo(p)
print("OK")
