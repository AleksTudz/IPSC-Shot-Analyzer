"""One first name changes everything, and no other name changes anything."""
import os, struct, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["DOOMWADDIR"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2
import numpy as np
from PySide6.QtGui import QGuiApplication
app = QGuiApplication([])
from ipsc import retro, retro_sound as S, retro_wad as W  # noqa: E402
from ipsc.export import export_video, has_audio  # noqa: E402
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer, compose_edit_view, qimage_to_rgb  # noqa: E402

W._places = lambda: []                              # not whatever is on this computer
W.wads.cache_clear()
d = tempfile.mkdtemp()
clip = os.path.join(d, "a.mp4")
v = cv2.VideoWriter(clip, cv2.VideoWriter_fourcc(*"mp4v"), 25, (1280, 720))
for k in range(150):
    f = np.full((720, 1280, 3), (90, 120, 140), np.uint8)
    cv2.circle(f, (200 + 5 * k, 300), 40, (40, 60, 200), -1)
    v.write(f)
v.release()


def stage(first, mode="hud", n=1, **k):
    ts = []
    for i in range(n):
        t = Track(video_path=clip, shooter=Shooter(first if i == 0 else "Åsa", "Öst", alpha=5, charlie=1, stage_place=2))
        t.beep_time = 1.5
        t.set_shots([2.4, 2.7, 3.2, 3.4, 4.0, 4.15])
        t.trace = [(q / 10, 0.2 + q / 100, 0.5) for q in range(50)]
        ts.append(t)
    return Project(mode=mode, tracks=ts, stage_name="Över ån", stage_no="2", match_name="Test", **k)


info = probe(clip)
frame = np.full((720, 1280, 3), (90, 120, 140), np.uint8)
# --- who it is for ---------------------------------------------------------------------------
assert all(retro.on(stage(n)) for n in ("Doomguy", " doomguy ", "DOOMGUY", "Doom Guy"))
assert not any(retro.on(stage(n)) for n in ("", "Doom", "Aleks", "Doomguy2"))

# --- every mode, the run and the end of it, drawn in the game's own colours and big pixels -----
colours = {tuple(c) for n in (0, 10) for c in W.palette(n)}
for mode, n, extra in (("hud", 1, {}), ("topdown", 1, {}), ("sbs", 2, {}), ("sbs", 2, {"layout": "ghost"})):
    c = Composer(stage("Doomguy", mode, n, **extra), [info] * n)
    lo, act, hi = c.tau_range()
    seen = []
    for tau in (lo, 0.05, 1.7, act + 0.4, hi - 0.05):
        q = qimage_to_rgb(c.compose(tau, [frame] * n))
        assert q.shape[:2] == (c.H, c.W)
        seen.append(q.copy())
    assert all(np.abs(a.astype(int) - b).mean() > 1 for a, b in zip(seen, seen[1:])), mode
    if mode == "hud":
        got = {tuple(x) for x in seen[2][::5, ::5].reshape(-1, 3)}
        assert len(got - colours) <= 12, f"{len(got - colours)} colours the game does not have"
plain = Composer(stage("Aleks"), [info])
assert len(np.unique(qimage_to_rgb(plain.compose(1.0, [frame])).reshape(-1, 3), axis=0)) > 256, "others keep the normal overlay"
im = compose_edit_view(stage("Doomguy").tracks[0], 0, frame, 3.0, stage("Doomguy"))
assert (im.width(), im.height()) == (1280, 720)

# --- a file of the original kind: its own music format reads the same as MIDI does --------------
mus = bytes([0x40, 0, 30, 0x90, 60 | 128, 100, 70, 0x80, 60, 35, 0x60])
W.wads()[-1].raw += b"MUS\x1a" + struct.pack("<HHHHHH", len(mus), 16, 1, 0, 0, 0) + mus
size = 16 + len(mus)
W.wads()[-1].where["D_OLD"] = (len(W.wads()[-1].raw) - size, size)
notes, length = W.music("D_OLD")
assert len(notes) == 1 and notes[0][2:4] == (30, 60) and abs(notes[0][1] - 0.5) < 1e-6, notes
a = S._tone(0, 69, 22050, 0)
hz = np.argmax(np.abs(np.fft.rfft(a))[20:]) + 20
assert min(abs(hz * S.SR / len(a) / 440 - m) for m in (0.5, 1, 2, 3)) < 0.02, "out of tune"

# --- exported, with sound although the clip has none -----------------------------------------------
out = os.path.join(d, "out.mp4")
export_video(stage("Doomguy"), out)
assert has_audio(out), "no music"
raw = os.path.join(d, "o.f32")
from ipsc.media import ffmpeg_exe  # noqa: E402
import subprocess  # noqa: E402
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", out, "-ac", "1", "-ar", "8000", "-f", "f32le", raw], check=True)
loud = np.fromfile(raw, "<f4")
assert np.sqrt((loud[4000:-4000] ** 2).mean()) > 0.02, "silent"
export_video(stage("Aleks"), out)
assert not has_audio(out), "nobody else gets music"
print("only him")
