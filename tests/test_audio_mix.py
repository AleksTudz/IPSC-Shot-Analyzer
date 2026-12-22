"""The film's sound, mixed for the preview: it lands where the picture is."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import audio_track
from ipsc.match import SUFFIX, Match
from ipsc.match_preview import Timeline
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track

F = ffmpeg_exe()
here = os.path.dirname(os.path.abspath(__file__))
clip = os.path.abspath(os.path.join(here, "testdata", "shooter1.mp4"))
root = tempfile.mkdtemp(prefix="ipsc-mix-")
music = os.path.join(root, "bed.wav")
subprocess.run([F, "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:sample_rate=48000", "-t", "8",
                "-c:a", "pcm_s16le", music], check=True, capture_output=True)

t = Track(video_path=clip, shooter=Shooter("Johan", "Andersson"))
t.beep_time = 1.0
t.set_shots([1.5, 2.0, 2.5])
pr = Project(stage_name="One", tracks=[t])
pr.export.preroll, pr.export.end_screen = 0.4, 1.2
sp = os.path.join(root, "one.ipsc.json")
open(sp, "w", encoding="utf-8").write(pr.to_json())

m = Match(name="Mix", base_dir=root)
m.add_stage(sp)
m.intro.enabled, m.intro.seconds = True, 3.0
m.audio.path = ""
m.audio.clips, m.audio.master = 1.0, 1.0
p = os.path.join(root, "mix" + SUFFIX)
m.save(p)
m = Match.load(p)
tl = Timeline(m)

R = audio_track.RATE


def energy(buf, a, b):
    part = buf[int(a * R):int(b * R)]
    return float(np.abs(part.astype(np.float64)).mean()) if len(part) else 0.0


# --- the title card is silent, the stage is not ---------------------------
buf = audio_track.build(m, tl)
assert len(buf) > 0 and buf.shape[1] == 2, buf.shape
assert abs(len(buf) / R - tl.total) < 0.1, "the mix must be as long as the film"
card = next(s for s in tl.slots if s.entry is None)
stage = next(s for s in tl.slots if s.entry is not None)
assert energy(buf, card.start + 0.1, card.end - 0.1) < 1.0, "the title card must be silent"
assert energy(buf, stage.start + 0.2, stage.end - 0.2) > 20, \
    "the stage's own sound must be in the mix"

# --- the clip level actually changes the level ----------------------------
loud = energy(buf, stage.start + 0.2, stage.end - 0.2)
m.audio.clips = 0.25
quarter = energy(audio_track.build(m, tl), stage.start + 0.2, stage.end - 0.2)
assert 0.15 < quarter / loud < 0.4, f"a quarter level should be about a quarter: {quarter / loud:.2f}"
m.audio.clips = 0.0
assert energy(audio_track.build(m, tl), stage.start + 0.2, stage.end - 0.2) < 1.0, \
    "a clip level of zero must be silent, not full volume"
m.audio.clips = 1.0

# --- the music goes where the timeline says -------------------------------
m.audio.path, m.audio.clips, m.audio.gain = music, 0.0, 1.0
m.audio.loop, m.audio.fade_in, m.audio.fade_out = False, 0.0, 0.0
m.audio.start, m.audio.trim_in, m.audio.trim_out = 2.0, 0.0, 0.0
b2 = audio_track.build(m, tl)
assert energy(b2, 0.1, 1.8) < 1.0, "nothing before the music starts"
assert energy(b2, 2.2, 3.5) > 20, "the music must come in at 2 s"

# --- a tail trim shortens what is heard -----------------------------------
m.audio.trim_out = 6.0                      # 8 s track, 2 s kept, placed at 2 s
b3 = audio_track.build(m, tl)
assert energy(b3, 2.2, 3.6) > 20, "the kept part still plays"
assert energy(b3, 4.5, min(5.8, tl.total - 0.1)) < 1.0, \
    "and nothing is heard past the trimmed end"

# --- looping fills the film, not looping does not -------------------------
m.audio.trim_out, m.audio.start = 0.0, 0.0
m.audio.loop = True
full = audio_track.build(m, tl)
assert energy(full, tl.total - 1.0, tl.total - 0.1) > 20, "looping must reach the end"
m.audio.loop = False
assert len(audio_track.build(m, tl)) == len(full), "not looping keeps the film's length"

# --- a fade is a ramp, not a switch ---------------------------------------
m.audio.fade_in = 2.0
fade = audio_track.build(m, tl)
early, later = energy(fade, 0.05, 0.3), energy(fade, 1.6, 1.9)
assert later > early * 3, f"the fade must ramp up: {early:.1f} then {later:.1f}"

# --- the signature only changes when the sound would ----------------------
sig = audio_track.signature(m, tl)
assert audio_track.signature(m, tl) == sig, "the same match gives the same signature"
m.name = "renamed"
assert audio_track.signature(m, tl) == sig, "a rename must not force a remix"
m.audio.gain = 0.2
assert audio_track.signature(m, tl) != sig, "a level change must force a remix"

# --- with no sound device it reports, rather than raising -----------------
pl = audio_track.Player()
assert pl.playing is False
pl.start(full, 0.0)                 # no portaudio here; must not raise
pl.stop()
assert isinstance(pl.problem, str)
print("OK")
