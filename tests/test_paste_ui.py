"""The paste dialog, and what it puts into the shooter form."""
import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.models import Project, Track, Shooter
from ipsc.ui.paste_dialog import PasteScoresDialog
from ipsc.ui.setup_dialog import SetupDialog

PASTE = """Rounds: 21
Max points: 105
Name 1. Eastcastle HF 6.2702 TIME 15.47 PTS 97 A 17 C 4 D 0 M 0 PROC 0 NS 0 VRF Y
Name 2. Robin Hallgren HF 5.2386 TIME 19.28 PTS 101 A 19 C 2 D 0 M 0 PROC 0 NS 0 VRF Y
Name 16. Viktor Nasstrom HF 1.5331 TIME 31.31 PTS 48 A 12 C 6 D 0 M 3 PROC 0 NS 0 VRF Y"""

# --- the dialog picks the right row by name -------------------------------
d = PasteScoresDialog(None, "Robin", "Hallgren")
assert d.row is None and not d.buttons.button(d.buttons.StandardButton.Ok).isEnabled(), \
    "nothing pasted: OK must be off"
d.text.setPlainText(PASTE)
assert len(d.rows) == 3
assert d.row is not None and d.row.name == "Robin Hallgren", "should preselect by name"
assert d.buttons.button(d.buttons.StandardButton.Ok).isEnabled()
assert d.rounds == 21 and d.min_shots() == 21, "the header's round count is offered as the minimum"
d.set_rounds.setChecked(False)
assert d.min_shots() is None, "and can be declined"
d.list.setCurrentRow(2)
assert d.row.name == "Viktor Nasstrom", "choosing another row changes the result"

# an unknown shooter: no guess, but the rows are still offered
u = PasteScoresDialog(None, "Someone", "Else")
u.text.setPlainText(PASTE)
assert len(u.rows) == 3 and u.list.currentRow() == 0, "falls back to the first row"

# junk in, nothing out, and OK stays off
j = PasteScoresDialog(None, "Robin", "Hallgren")
j.text.setPlainText("this is not a score table")
assert j.rows == [] and j.row is None
assert not j.buttons.button(j.buttons.StandardButton.Ok).isEnabled()

# --- applying it to the shooter form --------------------------------------
pr = Project(tracks=[Track(shooter=Shooter("Robin", "Hallgren")), Track(shooter=Shooter())])
dlg = SetupDialog(pr, None)
form = dlg.f1
row = [r for r in d.rows if r.name == "Robin Hallgren"][0]
form.apply_pasted(row, min_shots=21)
assert form.spins["alpha"].value() == 19 and form.spins["charlie"].value() == 2
assert form.spins["delta"].value() == 0 and form.spins["mike"].value() == 0
assert form.spins["no_shoot"].value() == 0 and form.spins["procedurals"].value() == 0
assert abs(form.otime.value() - 19.28) < 1e-6
assert abs(form.score.value() - 101) < 1e-6 and not form.auto.isChecked()
assert dlg.min_shots.value() == 21, "the stage minimum comes across too"
# isVisible() is False until the dialog is shown; isVisibleTo asks the question we mean
assert form.ssi_note.isVisibleTo(dlg) and "19A 2C 0D" in form.ssi_note.text()
assert "stage minimum 21" in form.ssi_note.text()

# ShooterForm.apply() writes the form into the shooter. Two things to know: the dialog works on a
# deep copy of the project so Cancel discards cleanly, so the values land on dlg.project and not on
# the one passed in; and the dialog's own _ok() is not called here because it can raise a modal,
# which never returns with nobody to dismiss it.
form.apply()
sh = dlg.project.tracks[0].shooter
assert (sh.alpha, sh.charlie, sh.delta, sh.mike) == (19, 2, 0, 0), "and reaches the shooter"
assert (sh.no_shoot, sh.procedurals) == (0, 0)
assert abs(sh.official_time - 19.28) < 1e-6 and abs(sh.score - 101) < 1e-6
assert pr.tracks[0].shooter.alpha == 0, "the project passed in is untouched until the dialog is accepted"
print("OK")
