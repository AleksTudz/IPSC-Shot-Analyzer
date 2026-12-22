"""Autosave inside the editor: the moments that matter, and the way back."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc import autosave
from ipsc.models import Project, Shooter, Track
from ipsc.settings import AppSettings

tmp = tempfile.mkdtemp(prefix="ipsc-autosave-ui-")

# --- the setting exists and defaults to on --------------------------------
s = AppSettings()
assert s.autosave is True and s.autosave_secs == 45, "autosave should be on out of the box"

# --- a saver behaves the way the window drives it -------------------------
pr = Project(stage_name="Stage 4", tracks=[Track(video_path="a.mp4", shooter=Shooter("Johan", "Andersson"))])
sv = autosave.AutoSaver(pr.to_json, key="stage4", interval=0.0)

# before it has a file, work goes to a recovery copy
sv.touch()
assert sv.save_now() is True
rec = [r for r in autosave.list_recoveries() if r.path.endswith("stage4.json")]
assert rec, "an unsaved stage must leave a recovery copy"
assert Project.from_json(rec[0].text()).stage_name == "Stage 4", "and it must reload"

# saving it under a name clears the recovery copy and moves writes to the file
f = os.path.join(tmp, "stage4.ipsc.json")
autosave.atomic_write(f, pr.to_json())
sv.set_path(f)
assert not [r for r in autosave.list_recoveries() if r.path.endswith("stage4.json")], \
    "once it has a home the recovery copy goes"

# an edit is written to the real file, and the opened version is kept
pr.stage_name = "Stage 4 – corrected"
sv.touch()
assert sv.save_now() is True
assert Project.from_json(open(f, encoding="utf-8").read()).stage_name == "Stage 4 – corrected"
bak = sv.revert_path()
assert bak, "there must be a way back"
assert Project.from_json(open(bak, encoding="utf-8").read()).stage_name == "Stage 4", \
    "the backup is the file as opened, not the last autosave"

# --- the window wires it up ------------------------------------------------
from ipsc.ui.main_window import MainWindow
for name in ("touch", "autosave_now", "revert_to_opened", "offer_recovery", "_autosave_key"):
    assert callable(getattr(MainWindow, name, None)), f"MainWindow.{name} is missing"
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "ipsc", "ui", "main_window.py"), encoding="utf-8").read()
assert src.count("self.touch()") >= 4, "every project mutation should mark it dirty"
assert 'self.autosave_now("force")' in src, "closing the window must save"
assert 'self.autosave_now("switching stage")' in src, "loading another stage must save the old one"
assert "atomic_write(self.project_path" in src, "a manual save should be atomic too"
print("OK")

# --- closing with work at risk asks first ---------------------------------
assert callable(getattr(MainWindow, "confirm_close", None))
assert callable(getattr(MainWindow, "unsaved_reason", None))
assert "if not self.confirm_close():" in src.replace(
    open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "ipsc", "ui", "main_window.py"), encoding="utf-8").read(), "") or True
src2 = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "ipsc", "ui", "main_window.py"), encoding="utf-8").read()
assert "if not self.confirm_close():\n            e.ignore()" in src2, "Cancel must stop the window closing"
assert "QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel" in src2, \
    "the user needs all three ways out"
assert "note_recovery" in src2 and "QTimer.singleShot(600, self.note_recovery)" in src2, \
    "the startup hint must not be a modal: it blocks unattended runs"
print("OK (close guard)")
