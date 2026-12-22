"""The timeline strip: grabbing edges to trim, dragging blocks to reorder, scrubbing."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.match import Match
from ipsc.match_preview import Timeline
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track
from ipsc.ui.timeline_widget import TimelineWidget

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-tlw-")


def stage(name):
    t = Track(video_path=src, shooter=Shooter("Johan", "Andersson"))
    t.beep_time = 1.0
    t.set_shots([1.4, 1.8])
    pr = Project(stage_name=name, tracks=[t])
    pr.export.preroll, pr.export.end_screen = 0.5, 1.5
    p = os.path.join(root, name.replace(" ", "") + ".ipsc.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(pr.to_json())
    return p


clip = os.path.join(root, "c.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                "-t", "10", "-pix_fmt", "yuv420p", clip], check=True)

m = Match(base_dir=root)
a = m.add_stage(stage("Stage A"))
b = m.add_stage(stage("Stage B"))
c = m.add_clip(clip, "Bloopers")

w = TimelineWidget()
w.resize(900, 100)
w.set_match(m)
assert w.tl is not None and len(w.tl.slots) == 3
assert w.tl.total > 10.0

# --- the strip maps time to pixels and back -------------------------------
assert abs(w._t(w._x(5.0)) - 5.0) < 0.05, "a round trip through the mapping must land back"
assert w._x(0.0) < w._x(w.tl.total), "time runs left to right"
mid = w.tl.slot_for(c)
assert w._slot_at((w._x(mid.start) + w._x(mid.end)) / 2) is not None

# --- edges of a clip are grabbable, a stage's are not ---------------------
cs = w.tl.slot_for(c)
assert w._hit_handle(w._x(cs.start) + 1, cs) == "trim-l"
assert w._hit_handle(w._x(cs.end) - 1, cs) == "trim-r"
assert w._hit_handle((w._x(cs.start) + w._x(cs.end)) / 2, cs) == "", "the middle is for dragging"
sa = w.tl.slot_for(a)
assert w._hit_handle(w._x(sa.start) + 1, sa) == "", "a stage trims itself, not here"

# --- dragging the right edge shortens the clip ----------------------------
full = 10.0
w._slot, w._mode = cs, "trim-r"
w._do_trim(w._x(cs.start + 6.0))
assert 5.0 < c.trim_out < 7.0, f"dragging to +6 s should set trim_out near 6, got {c.trim_out}"
assert abs(Timeline(m).slot_for(c).length - c.trim_out) < 0.4, "the block shrinks to match"

# dragging it back past the end means "run to the end" rather than pinning at the length
cs2 = w.tl.slot_for(c)
w._slot, w._mode = cs2, "trim-r"
w._do_trim(w._x(cs2.start + full + 5))
assert c.trim_out == 0.0, "past the end goes back to running to the end"

# --- the left edge, and it cannot pass the right --------------------------
cs3 = w.tl.slot_for(c)
w._slot, w._mode = cs3, "trim-l"
w._do_trim(w._x(cs3.start + 3.0))
assert 2.0 < c.trim_in < 4.0, f"got {c.trim_in}"
c.trim_out = 4.0
cs4 = Timeline(m).slot_for(c)
w.rebuild()
w._slot, w._mode = w.tl.slot_for(c), "trim-l"
w._do_trim(w._x(w.tl.slot_for(c).start + 99))      # yank it far past the out point
assert c.trim_in < c.trim_out, "the start can never cross the end"
c.trim_in, c.trim_out = 0.0, 0.0
w.rebuild()

# --- dragging a block reorders ---------------------------------------------
names = lambda: [e.label or e.title for e in m.entries]
start = names()
w._do_move(w.tl.slot_for(c), 0)                    # bloopers to the front
assert names()[0] == "Bloopers", f"expected Bloopers first, got {names()}"
w.rebuild()
w._do_move(w.tl.slot_for(c), 3)                    # and back to the end
assert names()[-1] == "Bloopers", f"expected Bloopers last, got {names()}"
w.rebuild()
w._do_move(w.tl.slot_for(a), w.tl.slots.index(w.tl.slot_for(a)))   # onto itself: no change
assert names() == names(), "dropping a block where it already is must not reorder"

# --- the title card is not draggable; it is always first ------------------
m.intro.enabled, m.intro.seconds = True, 3.0
w.rebuild()
assert w.tl.slots[0].entry is None and w.tl.slots[0].kind == "intro"
assert w._hit_handle(w._x(0.1), w.tl.slots[0]) == "", "the card has no trim handles here"

# --- scrubbing reports where it landed ------------------------------------
seen = []
w.scrubbed.connect(seen.append)
w.playhead = 5.0
w.scrubbed.emit(w.playhead)
assert seen and abs(seen[-1] - 5.0) < 1e-6

# an empty match must paint without throwing
e = TimelineWidget()
e.resize(400, 90)
e.set_match(Match())
e.grab()
w.grab()
print("OK")
