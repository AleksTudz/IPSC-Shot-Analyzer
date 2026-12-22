"""The music as a thing on the timeline: its shape, its edges, and where it lands."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])   # the overlay is painted with Qt
from ipsc import waveform
from ipsc.match import SUFFIX, Match
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track

F = ffmpeg_exe()
here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-audio-")


def run(*a):
    subprocess.run([F, "-y", "-v", "error", *a], check=True, capture_output=True)


# a 20 s track that is quiet, then loud, so a trim is measurable
music = os.path.join(root, "bed.wav")
run("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000", "-t", "20",
    "-af", "volume='if(lt(t,10),0.08,0.9)':eval=frame", "-c:a", "pcm_s16le", music)

# ---------- the shape ------------------------------------------------------
env = waveform.envelope(music)
assert abs(waveform.seconds(music) - 20.0) < 0.2, waveform.seconds(music)
quiet, loud = env[:len(env) // 2].mean(), env[len(env) // 2:].mean()
assert loud > quiet * 4, f"the drawing must show the loud half: {quiet:.3f} vs {loud:.3f}"

# bucketing keeps peaks rather than averaging them away
cols = waveform.buckets(env, 100)
assert len(cols) == 100 and cols.max() <= 1.0001
assert cols[80] > cols[20] * 4, "the loud end must still read as loud at 100 columns"
# a slice shows only what was asked for
tail = waveform.buckets(env, 50, start=12.0, length=8.0)
assert tail.min() > 0.5, "a slice of the loud half should be loud throughout"
# no audio at all is empty, not an error
silent = os.path.join(root, "silent.mp4")
run("-f", "lavfi", "-i", "color=c=black:s=64x64:r=10", "-t", "1", "-c:v", "libx264",
    "-pix_fmt", "yuv420p", silent)
assert len(waveform.envelope(silent)) == 0
assert len(waveform.envelope(os.path.join(root, "nope.wav"))) == 0

# ---------- the edges ------------------------------------------------------
m = Match(name="Bed", base_dir=root)
t = Track(video_path=src, shooter=Shooter("Johan", "Andersson"))
t.beep_time = 1.0
t.set_shots([1.5, 2.0, 2.5])
pr = Project(stage_name="One", tracks=[t])
pr.export.preroll, pr.export.end_screen = 0.3, 1.0
sp = os.path.join(root, "one.ipsc.json")
open(sp, "w", encoding="utf-8").write(pr.to_json())
m.add_stage(sp)
m.intro.enabled = False
m.audio.path, m.audio.duck, m.audio.loop = music, False, False
m.audio.gain, m.audio.fade_in, m.audio.fade_out = 0.9, 0.0, 0.0
assert m.audio.length(20.0) == 20.0
m.audio.trim_in, m.audio.trim_out = 2.0, 3.0
assert abs(m.audio.length(20.0) - 15.0) < 1e-6

# the edges survive a save and reload
m.audio.start = 2.0
p = os.path.join(root, "bed" + SUFFIX)
m.save(p)
back = Match.load(p)
assert (back.audio.start, back.audio.trim_in, back.audio.trim_out) == (2.0, 2.0, 3.0)
assert back.audio.loop is False
# an older match without these fields still loads, with the music at the top
old = Match.from_json('{"name":"old","audio":{"path":"x.wav","gain":0.4}}')
assert (old.audio.start, old.audio.trim_in, old.audio.trim_out, old.audio.loop) == (0.0, 0.0, 0.0, True)

# ---------- where it actually lands ---------------------------------------
# The clips are silenced for this: a stage's own gunfire is far louder than a music
# bed, so with it in the mix the measurement would be of the gunshots, not the music.
# And the levels are compared against each other rather than against a number I picked:
# what a sine of a given amplitude measures after resampling is not worth asserting.
from ipsc.match_export import export_match


def film_levels(trim_in):
    back.audio.trim_in, back.audio.trim_out = trim_in, 3.0
    back.audio.start = 2.0
    out = os.path.join(root, f"film{trim_in:g}.mp4")
    export_match(back, out)
    assert os.path.exists(out) and os.path.getsize(out) > 20000
    raw = subprocess.run([F, "-v", "error", "-i", out, "-vn", "-ac", "1", "-ar", "8000",
                          "-f", "f32le", "-"], capture_output=True).stdout
    pcm = np.frombuffer(raw, dtype="<f4")
    assert len(pcm) > 8000, "the film came out with no audio at all"

    def level(a, b):
        part = pcm[int(a * 8000):int(b * 8000)]
        return float(np.abs(part).mean()) if len(part) else 0.0

    return level(0.2, 1.8), level(2.3, 3.6)


back.audio.clips = 0.0
quiet_before, quiet_after = film_levels(0.0)    # from the top: the quiet half
loud_before, loud_after = film_levels(11.0)     # 11 s in: the loud half

# placed at 2 s, nothing sounds before it
assert quiet_before < 0.02 and loud_before < 0.02, \
    f"nothing should sound before 2 s: {quiet_before:.4f}, {loud_before:.4f}"
assert loud_after > loud_before * 5, \
    f"the music must come in at 2 s: {loud_before:.4f} before vs {loud_after:.4f} after"
# and the head trim decides which part of the track plays
assert loud_after > quiet_after * 5, \
    f"an 11 s head trim must land in the loud half: {quiet_after:.4f} untrimmed " \
    f"vs {loud_after:.4f} trimmed"

# a level of zero means zero, not "falsy, so use the default"
from ipsc.match_export import _level
assert _level(back.audio, "clips") == 0.0, "a clip level of 0 must stay 0"
back.audio.master = 0.0
assert _level(back.audio, "master") == 0.0
back.audio.master = None
assert _level(back.audio, "master") == 1.0, "missing falls back to the default"
back.audio.master = 1.0

# placed past the end of the film, the music is simply left out rather than crashing
back.audio.start = 9999.0
out2 = os.path.join(root, "late.mp4")
export_match(back, out2)
assert os.path.exists(out2) and os.path.getsize(out2) > 20000
print("OK")
