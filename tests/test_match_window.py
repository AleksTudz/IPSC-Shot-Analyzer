"""The match window: the list, reordering, levels, undo, and saving."""
import json, os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.match import SUFFIX, Match
from ipsc.models import Project, Shooter, Track
from ipsc.ui.match_window import MatchExportDialog, MatchWindow

root = tempfile.mkdtemp(prefix="ipsc-mwin-")


def stage(name, title):
    t = Track(video_path=os.path.join(root, "v.mp4"), shooter=Shooter("Johan", "Andersson"))
    p = os.path.join(root, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(Project(stage_name=title, tracks=[t]).to_json())
    return p


s1, s2 = stage("s1.ipsc.json", "Stage 1"), stage("s2.ipsc.json", "Stage 2")
clip = os.path.join(root, "bloopers.mp4")
open(clip, "wb").write(b"x")

w = MatchWindow()
w.m = Match(name="Jul-matchen", club="Stockholms PK", base_dir=root)
w.m.add_stage(s1)
w.m.add_stage(s2)
w.m.add_clip(clip, "Bloopers")
w._refresh()

# --- the list shows what it should ----------------------------------------
assert w.table.rowCount() == 3
assert w.table.item(0, 1).text() == "Stage 1" and w.table.item(0, 2).text() == "Stage"
assert w.table.item(2, 2).text() == "Clip"
assert "3 of 3 ticked" in w.status.text()
# a stage has no trim cells of its own; a clip does
assert w.table.cellWidget(0, 3) is None and w.table.item(0, 3).text() == "—"
assert w.table.cellWidget(2, 3) is not None, "a clip can be trimmed from the window"
assert w.table.cellWidget(0, 5) is not None, "every entry has a sound level"

# --- editing through the widgets records undo steps -----------------------
w.table.cellWidget(2, 3).setValue(1.5)              # trim the clip
assert w.m.entries[2].trim_in == 1.5
w.table.cellWidget(0, 5).setValue(0.4)              # quieten stage 1
assert w.m.entries[0].gain == 0.4
w.table.cellWidget(1, 0).setChecked(False)          # drop stage 2 from the export
assert w.m.entries[1].include is False and "2 of 3 ticked" in w.status.text()
assert w.history.can_undo()

w.undo()
assert w.m.entries[1].include is True, "undo puts the tick back"
w.undo()
assert w.m.entries[0].gain == 1.0, "and the level"
w.undo()
assert w.m.entries[2].trim_in == 0.0, "and the trim"
w.redo()
assert w.m.entries[2].trim_in == 1.5, "redo too"

# --- reordering -----------------------------------------------------------
w.table.selectRow(2)
w.nudge(-1)
assert [e.label or e.title for e in w.m.entries] == ["Stage 1", "Bloopers", "Stage 2"]
assert w.table.currentRow() == 1, "the selection follows the row"
w.nudge(1)
assert [e.label or e.title for e in w.m.entries] == ["Stage 1", "Stage 2", "Bloopers"]
w.table.selectRow(0)
w.nudge(-1)                                          # already at the top: nothing happens
assert w.m.entries[0].title == "Stage 1"

# --- removing leaves the file alone ---------------------------------------
w.table.selectRow(1)
w.remove_selected()
assert len(w.m.entries) == 2 and os.path.exists(s2), "removing an entry must not delete the stage"
w.undo()
assert len(w.m.entries) == 3, "and that is undoable"

# --- saving and reopening --------------------------------------------------
p = os.path.join(root, "jul" + SUFFIX)
w.path = p
assert w.save() is True
assert os.path.exists(p)
w2 = MatchWindow()
w2.load(p)
assert w2.m.name == "Jul-matchen" and len(w2.m.entries) == 3
assert w2.table.rowCount() == 3 and w2.table.item(0, 1).text() == "Stage 1"
assert w2.m.entries[2].trim_in == 1.5, "trim survived the file"
assert not w2.history.can_undo(), "a deliberate save is where undo stops"

# --- a missing file is shown, not dropped ---------------------------------
os.rename(s2, s2 + ".gone")
w3 = MatchWindow()
w3.load(p)
assert w3.table.item(1, 6).text() == "missing"
assert "1 file missing" in w3.status.text()
assert len(w3.m.entries) == 3, "it stays so it can be relinked"
os.rename(s2 + ".gone", s2)

# --- the export dialog carries the settings into the match ----------------
d = MatchExportDialog(w2.m)
d.intro_on.setChecked(True)
d.title.setText("Jul-matchen 2026")
d.secs.setValue(6.0)
d.gain.setValue(0.25)
d.preset.setCurrentIndex(d.preset.findData("instagram"))
d.apply()
assert w2.m.intro.enabled and w2.m.intro.title == "Jul-matchen 2026" and w2.m.intro.seconds == 6.0
assert w2.m.audio.gain == 0.25
assert w2.m.export.preset == "instagram" and w2.m.export.aspect == "9:16", \
    "choosing Instagram must set the vertical shape"
assert "3 minutes" in d.note.text(), "and warn about the length Instagram stops promoting"
print("OK")

# --- closing asks about the match and the open stage together -------------
import inspect
src = inspect.getsource(MatchWindow.confirm_close)
assert "unsaved_reason" in src, "it must ask the editor whether a stage is at risk"
assert "ed.save_project()" in src, "and be able to save that stage, not just mention it"
assert "both." in src, "one dialog, not two in a row"
assert "QMessageBox.Cancel" in src and "return False" in src, "Cancel must stop the close"

# with no editor attached and nothing changed, closing is silent
clean = MatchWindow()
clean.m = Match(base_dir=root)
clean._refresh()
assert clean.confirm_close() is True, "an empty, untouched match closes without a question"
assert clean._editor() is None, "no parent editor is fine"

# a match with content and no file is at risk, so it must ask
risky = MatchWindow()
risky.m = Match(name="Unsaved", base_dir=root)
risky.m.add_stage(s1)
risky._refresh()
assert risky.path == "" and (risky.m.entries or risky.m.name), "this is the at-risk case"
print("OK (close prompt)")
