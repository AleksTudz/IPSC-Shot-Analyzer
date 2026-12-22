"""The music lane on the timeline: it draws, it moves, and both its edges pull."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc.match import SUFFIX, Match
from ipsc.media import ffmpeg_exe
from ipsc.ui.match_window import MatchWindow

F = ffmpeg_exe()
here = os.path.dirname(os.path.abspath(__file__))
clip = os.path.abspath(os.path.join(here, "testdata", "shooter1.mp4"))
root = tempfile.mkdtemp(prefix="ipsc-lane-")
music = os.path.join(root, "bed.wav")
subprocess.run([F, "-y", "-v", "error", "-f", "lavfi",
                "-i", "sine=frequency=330:sample_rate=48000", "-t", "30",
                "-c:a", "pcm_s16le", music], check=True, capture_output=True)

m = Match(name="Lane", base_dir=root)
m.add_clip(clip, "Bloopers")
m.intro.enabled = False
p = os.path.join(root, "lane" + SUFFIX)
m.save(p)

w = MatchWindow()
w.load(p)
w.resize(1000, 460)
w.show()
app.processEvents()
tlw = w.timeline


def shot() -> np.ndarray:
    img = QImage(tlw.size(), QImage.Format_RGB32)
    tlw.render(img)
    b = img.constBits()
    a = np.frombuffer(b, dtype=np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return a[:, :img.width(), :3].copy()       # the view dies with the image; copy it


def press(x, y):
    tlw.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(x, y),
                                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))


def move(x, y):
    tlw.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(x, y),
                                   Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


def release():
    tlw.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(0, 0),
                                      Qt.LeftButton, Qt.NoButton, Qt.NoModifier))


# --- two lanes, music underneath the picture ------------------------------
vid, aud = tlw._track_rect(), tlw._audio_rect()
assert aud.top() > vid.bottom(), "the music lane belongs under the picture lane"
assert aud.height() > 30, "and must be tall enough to show a waveform"

# --- with no music it says so, and does not pretend to have a block -------
assert tlw._music_span() == (0.0, 0.0, 0.0)
assert tlw._audio_hit(aud.center().x()) == "", "an empty lane has nothing to grab"
empty = shot()

# --- with music it draws something ----------------------------------------
w.m.audio.path = music
w.m.audio.loop = False
w._refresh()
app.processEvents()
drawn = shot()
assert not np.array_equal(empty, drawn), "the music must actually be drawn"
band = drawn[int(aud.top()) + 6:int(aud.bottom()) - 6, :, :].astype(int)
green = float((band[:, :, 1] - band[:, :, 2]).mean())   # the waveform is green
assert green > 4, f"the lane should read green where the waveform is: {green:.1f}"

start, length, full = tlw._music_span()
assert abs(full - 30.0) < 0.3 and abs(length - full) < 1e-6 and start == 0.0

# --- the three places you can grab ----------------------------------------
y = aud.center().y()
assert tlw._audio_hit(tlw._x(0.0) + 1) == "a-trim-l"
assert tlw._audio_hit(tlw._x(length) - 1) == "a-trim-r"
mid = (tlw._x(0.0) + tlw._x(length)) / 2
assert tlw._audio_hit(mid) == "a-move"

# --- dragging the body moves it, as one undo step -------------------------
steps = len(w.history.steps)
press(mid, y)
move(mid + 80, y)
release()
app.processEvents()
moved = w.m.audio.start
assert moved > 0.2, f"dragging the block should move the music, start={moved}"
assert len(w.history.steps) == steps + 1, "a move is one undo step"
w.undo()
assert w.m.audio.start == 0.0, "undo must put the music back"
w.redo()
assert abs(w.m.audio.start - moved) < 1e-6

# --- the left edge trims the head and leaves the sound where it is --------
w.m.audio.start = 0.0
w._refresh()
press(tlw._x(0.0) + 1, y)
move(tlw._x(4.0), y)
release()
app.processEvents()
a = w.m.audio
assert a.trim_in > 1.0, f"the left edge should cut the head: trim_in={a.trim_in:.2f}"
assert abs(a.start - a.trim_in) < 0.3, \
    f"and move the block by the same amount so the sound does not slide: " \
    f"start={a.start:.2f} trim_in={a.trim_in:.2f}"

# --- the right edge trims the tail ----------------------------------------
w.m.audio.start, w.m.audio.trim_in, w.m.audio.trim_out = 0.0, 0.0, 0.0
w._refresh()
s2, l2, _ = tlw._music_span()
press(tlw._x(l2) - 1, y)
move(tlw._x(l2 * 0.5), y)
release()
app.processEvents()
assert w.m.audio.trim_out > 1.0, f"the right edge should cut the tail: {w.m.audio.trim_out:.2f}"
assert w.m.audio.start == 0.0, "trimming the tail must not move the block"
assert tlw._music_span()[1] < l2 * 0.75, "and the block must get shorter"

# --- a trim can be undone by dragging back out ----------------------------
# Dragging to 28 s of a 30 s track correctly leaves 2 s cut; only going past the end
# puts the edge back to "run to the end of the track", which is stored as no trim.
press(tlw._x(tlw._music_span()[1]) - 1, y)
move(tlw._x(28.0), y)
release()
assert abs(w.m.audio.trim_out - 2.0) < 0.3, \
    f"dragging to 28 s of 30 should leave 2 s cut: {w.m.audio.trim_out:.2f}"
press(tlw._x(tlw._music_span()[1]) - 1, y)
move(tlw._x(31.0), y)
release()
assert w.m.audio.trim_out == 0.0, \
    f"dragging past the end means no tail trim at all: {w.m.audio.trim_out:.2f}"

# --- the reset button clears placement and both edges ---------------------
w.m.audio.start, w.m.audio.trim_in, w.m.audio.trim_out = 3.0, 2.0, 1.0
w._reset_music()
assert (w.m.audio.start, w.m.audio.trim_in, w.m.audio.trim_out) == (0.0, 0.0, 0.0)
assert "starts at 0.0 s" in w.audio_where.text()

# --- pressing on an empty part of the lane still scrubs -------------------
w.m.audio.path = ""
w._refresh()
seen = []
tlw.scrubbed.connect(seen.append)
press(aud.center().x(), y)
release()
assert seen, "an empty music lane should still move the playhead"
# Not close(): this match has unsaved edits, and closing one raises a modal asking about
# them, which never returns with no one to answer it. Closing is covered in test_playback.
w.hide()
print("OK")
