"""Playing the film with sound: the mix is built once, and bows out gracefully."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.match import SUFFIX, Match
from ipsc.media import ffmpeg_exe
from ipsc.ui.match_window import MatchWindow
root = tempfile.mkdtemp()
music = os.path.join(root, "b.wav")
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=440:sample_rate=48000", "-t", "6",
                "-c:a", "pcm_s16le", music], check=True, capture_output=True)
m = Match(name="S", base_dir=root)
m.add_clip(os.path.join(os.path.dirname(os.path.abspath(__file__)), "testdata", "shooter1.mp4"), "Clip")
m.intro.enabled = False
m.audio.path = music
p = os.path.join(root, "s" + SUFFIX); m.save(p)
w = MatchWindow(); w.load(p); w.resize(900, 520)
assert w.play_sound.isChecked()
w.toggle_play()                     # builds the mix; no device here, so sound bows out
assert w._playing, "the picture must play even with no sound device"
assert w._mix is not None and len(w._mix) > 0, "the mix should still have been built"
assert w.play_sound.isChecked() is False, "with no device it should stop asking"
assert "sound" in w.at.text().lower(), w.at.text()
sig = w._mix_sig
w.stop_play(); w.toggle_play()
assert w._mix_sig == sig, "a second play must reuse the mix, not rebuild it"
w.stop_play()
w.m.audio.gain = 0.1
w.play_sound.setChecked(True)
w.toggle_play()
assert w._mix_sig != sig, "changing a level must rebuild the mix"
# a hand drag stops playback rather than fighting the tick
w.stop_play(); w.play_sound.setChecked(False); w.toggle_play()
assert w._playing
w.timeline.scrubbed.emit(1.0)
assert not w._playing, "dragging the playhead should stop playback"
w.hide()
print("OK")
