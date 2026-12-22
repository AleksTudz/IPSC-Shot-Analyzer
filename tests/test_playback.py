"""Playing the film in the preview: it must follow the clock, not fall behind it."""
import os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.match import SUFFIX, Match
from ipsc.models import Project, Shooter, Track
from ipsc.ui.match_window import MatchWindow

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-play-")


def stage(name):
    t = Track(video_path=src, shooter=Shooter("Johan", "Andersson"))
    t.beep_time = 1.0
    t.set_shots([1.4, 1.9, 2.4])
    pr = Project(stage_name=name, tracks=[t])
    pr.export.preroll, pr.export.end_screen = 0.4, 1.2
    p = os.path.join(root, name + ".ipsc.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(pr.to_json())
    return p


m = Match(name="Play", base_dir=root)
m.add_stage(stage("A"))
m.add_stage(stage("B"))
m.intro.enabled, m.intro.seconds, m.intro.title = True, 2.0, "PLAY"
p = os.path.join(root, "play" + SUFFIX)
m.save(p)

w = MatchWindow()
w.load(p)
w.resize(900, 600)
total = w.timeline.tl.total
assert total > 4.0

# --- it follows the wall clock, dropping frames rather than queueing them --
w.timeline.playhead = 0.0
w.toggle_play()
assert w._playing
start = time.time()
drawn = 0
while time.time() - start < 1.5:
    w._play_tick()
    drawn += 1
    app.processEvents()
elapsed = time.time() - start
w.stop_play()
assert abs(w.timeline.playhead - elapsed) < 0.35, \
    f"the playhead should track real time: {w.timeline.playhead:.2f}s after {elapsed:.2f}s"
assert drawn > 10, f"it should manage more than a slideshow, drew {drawn} frames in {elapsed:.1f}s"

# --- it stops at the end rather than running past it ----------------------
w.timeline.playhead = total - 0.08
w.toggle_play()
for _ in range(6):
    time.sleep(0.03)
    w._play_tick()
assert not w._playing, "playback must stop at the end of the film"
assert w.timeline.playhead <= total, "and not run past it"

# pressing play at the end starts again from the beginning
w.toggle_play()
assert w._playing and w.timeline.playhead < 0.5, "play at the end should rewind"
w.stop_play()

# --- editing the film while it plays stops playback -----------------------
w.toggle_play()
assert w._playing
w._refresh()
assert not w._playing, "an edit must stop playback rather than play the old film"

# --- and closing does not leave a timer running ---------------------------
w.toggle_play()
w.close()
assert not w._playing
print("OK")
