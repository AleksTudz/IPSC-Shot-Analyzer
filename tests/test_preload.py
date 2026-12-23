"""The film's sound is got ready in the background, before play is pressed."""
import os, subprocess, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc import audio_track
from ipsc.match import SUFFIX, Match
from ipsc.match_preview import Timeline
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track
from ipsc.ui.match_window import MatchWindow

F = ffmpeg_exe()
here = os.path.dirname(os.path.abspath(__file__))
clip = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-warm-")
music = os.path.join(root, "bed.wav")
subprocess.run([F, "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:sample_rate=48000", "-t", "6",
                "-c:a", "pcm_s16le", music], check=True, capture_output=True)

t = Track(video_path=clip, shooter=Shooter("A", "B"))
t.beep_time = 1.0
t.set_shots([1.5, 2.0, 2.5])
pr = Project(stage_name="One", tracks=[t])
pr.export.preroll, pr.export.end_screen = 0.3, 1.0
sp = os.path.join(root, "one.ipsc.json")
open(sp, "w", encoding="utf-8").write(pr.to_json())
m = Match(name="W", base_dir=root)
m.add_stage(sp)
m.add_clip(clip, "Bloopers")
m.intro.enabled = False
p = os.path.join(root, "w" + SUFFIX)
m.save(p)

w = MatchWindow()
w.load(p)
w.resize(900, 560)

# --- the Qt-dependent part is worked out separately, so the rest can thread
spans = audio_track.spans_for(w.m, w.timeline.tl)
assert spans and all(isinstance(v, tuple) and len(v) == 2 for v in spans.values()), spans
stage_path = [e.abs_path(w.m.base_dir) for e in w.m.entries if e.kind == "stage"][0]
assert stage_path in spans, "every stage's window should be worked out up front"

# and a build handed those spans never needs Qt for them
called = []
real = audio_track.stage_span
audio_track.stage_span = lambda p: (called.append(p), real(p))[1]
try:
    buf = audio_track.build(w.m, w.timeline.tl, spans=spans)
finally:
    audio_track.stage_span = real
assert len(buf) > 0 and not called, f"spans were supplied, yet it went back to Qt for {called}"

# --- loading a match starts the warm-up, and it finishes with a usable mix
assert w._warm_timer.isActive() or w._warm is not None or w._mix is not None, \
    "loading a film should begin getting its sound ready"
w._warm_timer.stop()
w._mix = w._mix_sig = None
w._warm_up()
assert w._warm is not None, "the warm-up should be running on a thread"
for _ in range(600):                         # it is a thread; give it time
    app.processEvents()
    if w._warm is None:
        break
    time.sleep(0.05)
assert w._warm is None, "the background decode did not finish"
assert w._mix is not None and len(w._mix) > 0, "and should have left a mix behind"
sig = w._mix_sig

# --- so pressing play costs nothing ---------------------------------------
a = time.time()
assert w._mix_ready() is True
assert time.time() - a < 0.25, "with the mix already made, play must not rebuild it"
assert w._mix_sig == sig, "and must not replace what was prepared"

# --- a change makes the old mix stale, and schedules another go -----------
w.m.audio.gain = 0.11
assert audio_track.signature(w.m, w.timeline.tl) != sig
w._warm_later()
assert w._warm_timer.isActive(), "a change should schedule a fresh warm-up"
w._warm_timer.stop()

# --- a mix that arrives for a film that has since changed is dropped ------
w._mix, w._mix_sig = None, None
w._warm_up()
w.m.audio.gain = 0.77                        # changed again while it decodes
for _ in range(600):
    app.processEvents()
    if w._warm is None:
        break
    time.sleep(0.05)
assert w._mix is None or w._mix_sig == audio_track.signature(w.m, w.timeline.tl), \
    "a mix of the film as it was is worse than none"
w.hide()
print("OK")
