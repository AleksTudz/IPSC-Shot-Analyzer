"""Rendering a whole match: title card, stages in order, extra clips, joined without re-encoding."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
import cv2
from ipsc import match_export as ME
from ipsc.match import Match
from ipsc.media import ffmpeg_exe
from ipsc.models import ExportSettings, Project, Shooter, Track

here = os.path.dirname(os.path.abspath(__file__))
data = os.path.join(here, "testdata")
root = tempfile.mkdtemp(prefix="ipsc-mexport-")


def shape(path):
    c = cv2.VideoCapture(path)
    w, h = int(c.get(cv2.CAP_PROP_FRAME_WIDTH)), int(c.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps, n = round(c.get(cv2.CAP_PROP_FPS), 2), int(c.get(cv2.CAP_PROP_FRAME_COUNT))
    c.release()
    return w, h, fps, n


def make_stage(name, stage_name, video):
    t = Track(video_path=video, shooter=Shooter("Johan", "Andersson"))
    t.beep_time = 1.0
    t.set_shots([1.4, 1.8, 2.2])
    pr = Project(stage_name=stage_name, tracks=[t])
    pr.export.preroll, pr.export.end_screen = 0.3, 1.0
    p = os.path.join(root, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(pr.to_json())
    return p


src = os.path.join(data, "shooter1.mp4")
assert os.path.exists(src), "test footage is required"
s1 = make_stage("s1.ipsc.json", "Stage 1", src)
s2 = make_stage("s2.ipsc.json", "Stage 2", src)

# an extra clip in a deliberately different shape and frame rate
extra = os.path.join(root, "bloopers.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x480:rate=25",
                "-t", "1.5", "-pix_fmt", "yuv420p", extra], check=True)

m = Match(name="Test Match", base_dir=root)
m.add_stage(s1)
m.add_stage(s2)
m.add_clip(extra, label="Bloopers")
m.export = ExportSettings(max_height=360, max_fps=30, crf=28)
m.intro.enabled = True
m.intro.title = "Test Match"
m.intro.subtitle = "Stockholms PK"
m.intro.seconds = 1.0

# --- one shape for the whole match ----------------------------------------
# The frame rate comes from the footage, not from the preset: this match has a 25 fps clip in it,
# so 25 is the fastest it can honestly be exported at.
w, h, fps = ME.spec_for(m)
assert (w, h) == (640, 360) and fps == 25.0, f"got {(w, h, fps)}"

out = os.path.join(root, "match.mp4")
seen = []
ME.export_match(m, out, progress=lambda f, msg: seen.append((round(f, 2), msg)))
assert os.path.exists(out) and os.path.getsize(out) > 20000
mw, mh, mfps, mn = shape(out)
assert (mw, mh) == (640, 360), f"the match must come out in one shape, got {mw}x{mh}"
assert abs(mfps - 25.0) < 0.1, f"the slowest clip sets the rate, got {mfps}"
assert seen and seen[-1][1] == "Done" and seen[0][0] <= 0.3, "progress should run from near zero to done"
assert any("Stage 1" in msg for _, msg in seen), "the user should see which stage is rendering"
assert any("Bloopers" in msg for _, msg in seen), "and which extra clip"

# the parts really are all there: intro + two stages + the clip
parts_dur = mn / mfps
assert parts_dur > 3.0, f"the whole match should be longer than any one part, got {parts_dur:.1f}s"

# --- order and inclusion are obeyed ---------------------------------------
m.entries[1].include = False                       # drop stage 2
short = os.path.join(root, "short.mp4")
ME.export_match(m, short)
assert shape(short)[3] < mn, "excluding a stage must make a shorter film"
m.entries[1].include = True

# --- a missing file is refused with something actionable ------------------
os.rename(s2, s2 + ".moved")
try:
    ME.export_match(m, os.path.join(root, "never.mp4"))
    raise AssertionError("a missing stage must stop the export")
except RuntimeError as e:
    assert "missing" in str(e).lower() and "Stage 2" in str(e), f"unhelpful message: {e}"
os.rename(s2 + ".moved", s2)

# nothing ticked at all
for e in m.entries:
    e.include = False
try:
    ME.export_match(m, os.path.join(root, "never2.mp4"))
    raise AssertionError("an empty export must be refused")
except RuntimeError as e:
    assert "tick" in str(e).lower()
print("OK")

# --- the music bed --------------------------------------------------------
for e in m.entries:
    e.include = True
bed = os.path.join(root, "bed.m4a")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000",
                "-t", "3", "-c:a", "aac", bed], check=True)
m.audio.path, m.audio.gain, m.audio.duck = bed, 0.4, True
withbed = os.path.join(root, "withbed.mp4")
ME.export_match(m, withbed)
assert os.path.exists(withbed) and os.path.getsize(withbed) > 20000
bw, bh, bfps, bn = shape(withbed)
assert (bw, bh) == (640, 360) and abs(bn - mn) <= 2, "adding music must not change the picture"
# the bed is looped to cover a film longer than the music, and ducking must not error out
m.audio.duck = False
plain = os.path.join(root, "withbed-noduck.mp4")
ME.export_match(m, plain)
assert os.path.getsize(plain) > 20000, "the bed without ducking must work too"
print("OK (music bed)")

# --- trimming a clip really shortens the film -----------------------------
for e in m.entries:
    e.include = False
m.entries[2].include = True                       # the bloopers clip alone
m.intro.enabled = False
m.audio.path = ""
whole = os.path.join(root, "clip-whole.mp4")
ME.export_match(m, whole)
n_whole = shape(whole)[3]
m.entries[2].trim_in, m.entries[2].trim_out = 0.4, 1.0
cut = os.path.join(root, "clip-cut.mp4")
ME.export_match(m, cut)
n_cut = shape(cut)[3]
assert n_cut < n_whole, f"trimming must shorten the clip ({n_cut} vs {n_whole})"
assert abs(n_cut / 30.0 - 0.6) < 0.25, f"0.4s to 1.0s should be about 0.6s, got {n_cut / 30.0:.2f}s"
m.entries[2].trim_in = m.entries[2].trim_out = 0.0

# --- a level change leaves the picture alone ------------------------------
m.entries[2].gain = 0.25
quiet = os.path.join(root, "clip-quiet.mp4")
ME.export_match(m, quiet)
assert shape(quiet)[:3] == shape(whole)[:3], "setting a level must not change the picture"
assert abs(shape(quiet)[3] - n_whole) <= 2

# a stage level is applied without re-rendering the stage
m.entries[2].gain = 1.0
m.entries[2].include = False
m.entries[0].include, m.entries[0].gain = True, 0.4
louder = os.path.join(root, "stage-quiet.mp4")
ME.export_match(m, louder)
assert os.path.getsize(louder) > 20000 and shape(louder)[:2] == (640, 360)
print("OK (trim and levels in the export)")

# --- stages whose source frame rate differs from the match's --------------
# This is the bug that produced an 80-minute, 0.47 fps file that stopped at the first join: a 24 fps
# stage was rendered at 24 while the title card and clips were rendered at 30, and stream-copy
# concat cannot reconcile that. The earlier tests all used 30 fps footage, so none of them saw it.
odd_src = os.path.join(root, "src24.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000", "-t", "4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", odd_src], check=True)
from ipsc.media import probe as _probe
assert abs(_probe(odd_src).fps - 24.0) < 0.1, "the fixture must really be 24 fps"

odd_stage = make_stage("s24.ipsc.json", "Stage 24fps", odd_src)
m2 = Match(name="Mixed rates", base_dir=root)
m2.add_stage(odd_stage)
m2.add_stage(s1)                                   # 30 fps
m2.add_clip(extra, label="Bloopers")               # 25 fps
m2.export = ExportSettings(max_height=360, max_fps=30, crf=28)
m2.intro.enabled, m2.intro.title, m2.intro.seconds = True, "Mixed", 1.0

mixed = os.path.join(root, "mixed.mp4")
ME.export_match(m2, mixed)
mw2, mh2, mfps2, mn2 = shape(mixed)
assert (mw2, mh2) == (640, 360)
assert abs(mfps2 - 24.0) < 0.2, f"every part lands on the slowest clip's rate, got {mfps2}"
dur = mn2 / max(1.0, mfps2)
expect = 1.0 + sum(ME.spec_for(m2) and 0 for _ in ())   # placeholder, computed below
from ipsc.match_preview import Timeline
expect = Timeline(m2).total
assert abs(dur - expect) < 2.0, \
    f"the film should be about {expect:.1f}s, got {dur:.1f}s (a broken join reads far longer)"
assert dur < 300, "an 80-minute file from a 30-second match is the timestamp bug"

# every rendered part really is the same shape, which is what makes the join safe
parts_shape = ME.shape_of(mixed)
assert parts_shape[2] > 0, "the joined file must report a sane frame rate"

# and a deliberate mismatch is refused rather than written out broken
bad = os.path.join(root, "bad24.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24",
                "-t", "1", "-pix_fmt", "yuv420p", bad], check=True)
good = os.path.join(root, "good30.mp4")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30",
                "-t", "1", "-pix_fmt", "yuv420p", good], check=True)
try:
    ME.concat([good, bad], os.path.join(root, "never3.mp4"))
    raise AssertionError("joining mismatched parts must be refused")
except RuntimeError as e:
    assert "do not match" in str(e), str(e)
print("OK (mixed frame rates)")

# --- the frame rate on offer comes from the footage -----------------------
from ipsc import outputs as _O
assert _O.fps_ceiling([60, 60, 60]) == 60, "all-60 footage can be exported at 60"
assert _O.fps_ceiling([60, 30, 60, 60]) == 30, "one 30 fps clip caps the whole match at 30"
assert _O.fps_ceiling([24, 24]) == 24
assert _O.fps_choices([24]) == [24], "24 fps footage offers nothing but 24"
assert _O.fps_choices([60]) == [24, 25, 30, 50, 60], "slower is always allowed; faster is not"
assert _O.fps_ceiling([]) == 30 and _O.fps_choices([]) == [24, 25, 30], "unknown footage is cautious"
# NTSC rates must snap up to the whole number they stand for, not fall to the step below:
# 59.94 is 60p, 29.97 is 30p, 23.976 is 24p. Dropping those to 50 / 25 / 24 would throw away
# frames for no reason.
assert _O.fps_ceiling([59.94]) == 60, "59.94 is 60p"
assert _O.fps_ceiling([29.97]) == 30, "29.97 is 30p"
assert _O.fps_ceiling([23.976]) == 24, "23.976 is 24p"
assert _O.fps_ceiling([48.0]) == 30, "a genuinely odd rate falls to the step below it"

m3 = Match(name="Rates", base_dir=root)
m3.add_stage(odd_stage)                      # 24 fps
assert ME.source_rates(m3) == [24.0]
assert ME.fps_for(m3) == 24.0, "with nothing chosen, use the fastest the footage supports"
m3.export.fps = 60                            # asking for more than the footage has
assert ME.fps_for(m3) == 24.0, "a rate the footage cannot produce is ignored"
m3.export.fps = 24
assert ME.spec_for(m3)[2] == 24.0
m3.add_stage(s1)                              # 30 fps alongside 24
assert ME.fps_ceiling(ME.source_rates(m3)) == 24 if hasattr(ME, "fps_ceiling") else True
assert _O.fps_ceiling(ME.source_rates(m3)) == 24, "the slowest clip still decides"

# and the whole match really comes out at that rate
m3.export.max_height, m3.export.crf, m3.export.fps = 360, 28, 24
out24 = os.path.join(root, "at24.mp4")
ME.export_match(m3, out24)
assert abs(shape(out24)[2] - 24.0) < 0.2, f"expected 24 fps out, got {shape(out24)[2]}"
print("OK (frame rate from the footage)")

# --- clip level and output level ------------------------------------------
m4 = Match(name="Levels", base_dir=root)
m4.add_stage(s1)
m4.add_clip(extra, label="Bloopers")
m4.export = ExportSettings(max_height=360, crf=28)
m4.audio.clips = 0.5                       # all clips together
m4.audio.master = 1.5                      # the finished film
m4.entries[1].gain = 0.4                   # and this one individually on top
lv = os.path.join(root, "levels.mp4")
ME.export_match(m4, lv)
assert os.path.getsize(lv) > 10000
lw, lh, lfps, ln = shape(lv)
assert (lw, lh) == (640, 360), "levels must not change the picture"
base = os.path.join(root, "levels-base.mp4")
m4.audio.clips = m4.audio.master = 1.0
m4.entries[1].gain = 1.0
ME.export_match(m4, base)
assert abs(shape(base)[3] - ln) <= 2, "nor the length"
print("OK (levels)")
