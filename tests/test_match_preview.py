"""The match timeline: where each entry sits, and a frame from any point in the film."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import match_preview as MP
from ipsc.match import Match
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-tl-")


def make_stage(name):
    t = Track(video_path=src, shooter=Shooter("Johan", "Andersson"))
    t.beep_time = 1.0
    t.set_shots([1.4, 1.8, 2.2])
    pr = Project(stage_name=name, tracks=[t])
    pr.export.preroll, pr.export.end_screen = 0.5, 2.0
    p = os.path.join(root, name.replace(" ", "") + ".ipsc.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(pr.to_json())
    return p


clip = os.path.join(root, "extra.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                "-t", "6", "-pix_fmt", "yuv420p", clip], check=True)

m = Match(name="Test", base_dir=root)
s1 = m.add_stage(make_stage("Stage 1"))
s2 = m.add_stage(make_stage("Stage 2"))
c = m.add_clip(clip, "Bloopers")

# --- durations and running order -----------------------------------------
tl = MP.Timeline(m)
assert len(tl.slots) == 3, "no title card yet"
assert abs(MP.source_length(c, m) - 6.0) < 0.3, f"the clip is 6 s, got {MP.source_length(c, m)}"
assert tl.slots[0].start == 0.0
assert abs(tl.slots[1].start - tl.slots[0].length) < 1e-6, "each entry starts where the last ended"
assert abs(tl.total - sum(s.length for s in tl.slots)) < 1e-6
for s in tl.slots[:2]:
    assert s.length > 2.0, "a stage runs its lead-in, the run and the result screen"

# --- trimming changes the length and everything after it ------------------
before = tl.total
c.trim_in, c.trim_out = 1.0, 4.0
tl2 = MP.Timeline(m)
assert abs(tl2.slots[2].length - 3.0) < 0.2, f"1.0 to 4.0 is 3 s, got {tl2.slots[2].length}"
assert tl2.total < before, "trimming shortens the film"
c.trim_in, c.trim_out = 2.0, 0.0
assert abs(MP.Timeline(m).slots[2].length - 4.0) < 0.3, "no end set runs to the end of the clip"
c.trim_in = c.trim_out = 0.0

# --- the title card takes its place at the front --------------------------
m.intro.enabled, m.intro.seconds, m.intro.title = True, 3.0, "Test Match"
tl3 = MP.Timeline(m)
assert len(tl3.slots) == 4 and tl3.slots[0].kind == "intro" and tl3.slots[0].length == 3.0
assert abs(tl3.slots[1].start - 3.0) < 1e-6, "the first stage now starts after the card"

# --- an unticked entry leaves the timeline --------------------------------
s2.include = False
tl4 = MP.Timeline(m)
assert len(tl4.slots) == 3 and all(s.entry is not s2 for s in tl4.slots)
s2.include = True

# --- finding what is on screen at a moment --------------------------------
tl5 = MP.Timeline(m)
slot, off = tl5.at(1.0)
assert slot.kind == "intro" and abs(off - 1.0) < 1e-6
slot, off = tl5.at(tl5.slots[1].start + 0.4)
assert slot.entry is s1 and abs(off - 0.4) < 1e-6, "offsets are relative to the entry"
slot, _ = tl5.at(tl5.total + 99)
assert slot is tl5.slots[-1], "past the end stays on the last entry rather than failing"
assert tl5.slot_for(c) is tl5.slots[-1]

# --- frames -----------------------------------------------------------------
pv = MP.Preview(m, height=180)
try:
    f = pv.frame(tl5, 1.0)
    assert f is not None and f.shape[0] == 180, f"title card frame: {None if f is None else f.shape}"
    f2 = pv.frame(tl5, tl5.slots[1].start + 0.6)       # inside a stage: goes through the overlay
    assert f2 is not None and f2.ndim == 3 and f2.shape[2] == 3
    assert f2.shape[0] <= 190, "the preview renders small so scrubbing stays quick"
    f3 = pv.frame(tl5, tl5.slots[-1].start + 1.0)      # inside the clip
    assert f3 is not None and f3.ndim == 3
    # the clip's trim must move which frame comes back
    c.trim_in = 3.0
    tl6 = MP.Timeline(m)
    f4 = pv.frame(tl6, tl6.slots[-1].start + 0.2)
    assert f4 is not None
    c.trim_in = 0.0
finally:
    pv.close()

# --- a missing file must not throw ----------------------------------------
gone = m.add_clip(os.path.join(root, "nope.mp4"), "Missing")
tl7 = MP.Timeline(m)
pv2 = MP.Preview(m, height=120)
try:
    assert pv2.frame(tl7, tl7.slot_for(gone).start + 0.1) is None, "no frame, but no crash either"
finally:
    pv2.close()
print("OK")
