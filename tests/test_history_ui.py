"""Undo/redo in the editor: every kind of edit, and the history surviving a save and reload."""
import copy, json, os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc import history as hist
from ipsc.models import Project, Shooter, Track

tmp = tempfile.mkdtemp(prefix="ipsc-hist-ui-")


def stage():
    t = Track(video_path="a.mp4", shooter=Shooter("Johan", "Andersson"))
    t.beep_time = 25.0
    t.set_shots([26.0 + 0.3 * k for k in range(8)])
    t.trace = [(25.0 + 0.04 * k, 0.3, 0.7) for k in range(300)]
    return Project(stage_name="Stage 4", tracks=[t])


# --- the history rides in the project file --------------------------------
pr = stage()
assert pr.history == "", "a new stage starts with no history"
h = hist.History()
s0 = json.loads(pr.to_json()); s0.pop("history", None)
s1 = copy.deepcopy(s0); s1["tracks"][0]["shots"].append(29.0)
s2 = copy.deepcopy(s1); s2["stage_name"] = "Stage 4 – corrected"
h.push(s0, s1, "edit shots")
h.push(s1, s2, "rename")
pr2 = Project.from_json(json.dumps({**s2, "history": h.to_blob()}))
assert pr2.history, "the blob must be written into the project"
text = pr2.to_json()
back = Project.from_json(text)
assert back.history == pr2.history, "and survive a round trip through the file"

h2 = hist.History.from_blob(back.history)
assert h2.can_undo() and [s.label for s in h2.steps] == ["edit shots", "rename"]
cur = json.loads(back.to_json()); cur.pop("history", None)
cur = h2.undo(cur)
assert cur["stage_name"] == "Stage 4", "undo works after reopening the file"
cur = h2.undo(cur)
assert len(cur["tracks"][0]["shots"]) == 8, "and keeps going back"
assert not h2.can_undo()
cur = h2.redo(cur); cur = h2.redo(cur)
assert cur["stage_name"] == "Stage 4 – corrected", "redo too"

# the history must not grow by describing itself
assert "history" not in json.dumps([[s.label, s.before, s.after] for s in h2.steps]), \
    "the history is not part of the state it tracks"

# --- the editor is wired to it --------------------------------------------
from ipsc.ui.main_window import MainWindow
for name in ("begin_edit", "commit_edit", "undo", "redo", "_state", "_apply_state"):
    assert callable(getattr(MainWindow, name, None)), f"MainWindow.{name} is missing"
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "ipsc", "ui", "main_window.py"), encoding="utf-8").read()
assert "undo_stack" not in src, "the old deep-copy stack must be gone"
assert src.count("self.begin_edit(") >= 3, "every edit site should open a step"
assert "self.commit_edit()" in src and "def refresh" in src, "refresh records the step"
assert "self.history.mark_saved()" in src, "a deliberate save is the point undo stops at"
assert "self.project.history = self.history.to_blob()" in src
assert 'self.act_redo.setShortcuts(["Ctrl+Shift+Z", "Ctrl+Y"])' in src, "redo needs a key"
assert "hist.History.from_blob" in src, "opening a stage restores its history"

# --- a save really does draw the line -------------------------------------
h3 = hist.History()
st = json.loads(stage().to_json()); st.pop("history", None)
for i in range(3):
    nx = copy.deepcopy(st); nx["min_shots"] = i + 1
    h3.push(st, nx, f"before save {i}")
    st = nx
h3.mark_saved()
assert h3.to_blob() == "", "nothing outstanding right after saving"
nx = copy.deepcopy(st); nx["min_shots"] = 99
h3.push(st, nx, "after save")
kept = hist.History.from_blob(h3.to_blob())
assert [s.label for s in kept.steps] == ["after save"], "only what came after the save is kept"
print("OK")
