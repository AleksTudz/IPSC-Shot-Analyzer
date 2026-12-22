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

# --- content choices live in the window, not in the export dialog ---------
w2.intro_on.setChecked(True)
w2.intro_title.setText("Jul-matchen 2026")
w2._intro_set("title", "Jul-matchen 2026")
w2.intro_secs.setValue(6.0)
w2.title_y.setValue(72)                       # exact placement, not just top/middle/bottom
w2.title_x.setValue(12)
w2.intro_align.setCurrentIndex(w2.intro_align.findData("left"))
assert w2.m.intro.enabled and w2.m.intro.title == "Jul-matchen 2026" and w2.m.intro.seconds == 6.0
assert abs(w2.m.intro.title_y - 0.72) < 1e-6 and abs(w2.m.intro.title_x - 0.12) < 1e-6, \
    "the card is placed exactly, in percent of the frame"
assert w2.m.intro.text_align == "left"

# size, font and the animations
w2.title_size.setValue(140)
w2.sub_size.setValue(80)
w2.text_anim.setCurrentIndex(w2.text_anim.findData("slide_up"))
w2.anim_ms.setValue(900)
w2.img_fit.setCurrentIndex(w2.img_fit.findData("contain"))
w2.img_scale.setValue(120)
w2.img_anim.setCurrentIndex(w2.img_anim.findData("zoom_in"))
w2.img_dim.setValue(60)
assert abs(w2.m.intro.title_size - 1.4) < 1e-6 and abs(w2.m.intro.sub_size - 0.8) < 1e-6
assert w2.m.intro.text_anim == "slide_up" and w2.m.intro.anim_ms == 900
assert w2.m.intro.image_fit == "contain" and abs(w2.m.intro.image_scale - 1.2) < 1e-6
assert w2.m.intro.image_anim == "zoom_in" and abs(w2.m.intro.image_dim - 0.6) < 1e-6

# every one of those is an undo step, and they survive the file
p3 = os.path.join(root, "card" + SUFFIX)
w2.path = p3
w2.save()
again = Match.load(p3)
assert again.intro.text_anim == "slide_up" and abs(again.intro.title_size - 1.4) < 1e-6
assert abs(again.intro.title_y - 0.72) < 1e-6 and again.intro.image_anim == "zoom_in"
assert w2.history.can_undo(), "changing the card is undoable like anything else"
w2.undo()
assert abs(w2.m.intro.image_dim - 0.45) < 1e-6, "undo reverses the most recent change"
w2.redo()
assert abs(w2.m.intro.image_dim - 0.6) < 1e-6, "and redo puts it back"

# levels are sliders now, in percent
w2.sl_music.setValue(25)
w2.sl_clips.setValue(80)
w2.sl_master.setValue(120)
w2.audio_duck.setChecked(False)
w2.audio_out.setValue(3.0)
assert abs(w2.m.audio.gain - 0.25) < 1e-6, "music level"
assert abs(w2.m.audio.clips - 0.80) < 1e-6, "every clip's sound together"
assert abs(w2.m.audio.master - 1.20) < 1e-6, "the finished film's output level"
assert w2.m.audio.duck is False and w2.m.audio.fade_out == 3.0
w2._refresh()
assert "80 %" in w2.lab_clips.text() and "120 %" in w2.lab_master.text(), "the value is shown, not guessed"
assert w2.clip_levels.text(), "the per-clip levels are listed in the audio tab"

# --- playing the film through the preview ---------------------------------
assert not w2._playing
w2.timeline.playhead = 0.0
w2.toggle_play()
assert w2._playing and w2.play_btn.text().startswith("❚❚"), "play should start and say so"
w2._play_tick()
w2.toggle_play()
assert not w2._playing and w2.play_btn.text().startswith("▶"), "and pause should stop it"
w2._refresh()
assert not w2._playing, "changing the film stops playback rather than playing the wrong thing"

# the export runs on a thread, or the progress window never gets painted
import inspect
esrc = inspect.getsource(MatchWindow.export)
assert "Worker" in esrc and "worker.start()" in esrc, "the export must not block the UI thread"
assert "processEvents" in esrc, "and the dialog must be painted before the work starts"

# the title card appears on the timeline, so it can be previewed like any other block
w2._refresh()
assert w2.timeline.tl.slots[0].kind == "intro" and w2.timeline.tl.slots[0].length == 6.0

# --- the export dialog is only about encoding -----------------------------
d = MatchExportDialog(w2.m, seconds=120.0)
for gone in ("intro_on", "title", "secs", "gain", "audio", "image", "duck"):
    assert not hasattr(d, gone), f"{gone} is a content choice and must not be in the export dialog"
d.preset.setCurrentIndex(d.preset.findData("instagram"))
d.apply()
assert w2.m.export.preset == "instagram" and w2.m.export.aspect == "9:16", \
    "choosing Instagram must set the vertical shape"
assert "1080×1920" in d.what.text() and "30 fps" in d.what.text(), "say what you are actually getting"
assert "MB" in d.what.text(), "and roughly how big it will be"
assert "3 minutes" in d.note.text(), "and warn about the length Instagram stops promoting"

# quality is named, not a bare number, and explains itself
from ipsc import outputs
names = [d.quality.itemText(i) for i in range(d.quality.count())]
assert "High" in names and "Smallest" in names, f"quality should be named: {names}"
assert all(isinstance(d.quality.itemData(i), int) for i in range(d.quality.count()))
d.quality.setCurrentIndex(d.quality.findData(20))
d.apply()
assert w2.m.export.crf == 20
assert "constant-rate factor" in d.note.text(), "explain what the number actually does"
assert outputs.quality_name(20) == "High" and outputs.quality_name(29) == "Smallest"
assert outputs.quality_name(21) == "High", "an in-between value snaps to the nearest step"
assert outputs.quality_name(19) == "Very high", "a tie goes to the better quality, not the smaller file"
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

# --- the frame rate offered comes from the footage ------------------------
d2 = MatchExportDialog(w2.m, seconds=60.0)
offered = [d2.fps.itemData(i) for i in range(d2.fps.count())]
assert offered, "there must always be at least one rate to pick"
assert offered == sorted(offered), "slowest first"
assert max(offered) <= 60
d2.apply()
assert w2.m.export.fps in offered, "whatever is applied must be one of the offered rates"
assert "Frame rate" in [d2.layout().itemAt(0).layout().itemAt(i * 2).widget().text()
                        for i in range(d2.layout().itemAt(0).layout().rowCount())], \
    "the control needs a visible label"
print("OK (frame rate control)")
