import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ipsc.media import load_audio  # noqa: E402
from ipsc.detect import detect_beep, detect_shots, compute_motion, visual_confidence, track_shooter  # noqa: E402
from make_test_video import make  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
d.mkdir(exist_ok=True)
p = d / "shooter1.mp4"
beep, shots = make(p)
make(d / "shooter2.mp4", beep=1.4, shots=(2.10, 2.38, 2.60, 3.95, 4.20, 4.41, 5.70, 5.95, 7.30, 7.55),
     path_offset=0.8, seed=2)

audio = load_audio(str(p))
b = detect_beep(audio)
print("beep", b, "expected", beep)
assert b and abs(b.time - beep) < 0.01
found = detect_shots(audio, b.time)
print("shots", [round(x, 3) for x in found])
assert len(found) == len(shots), (len(found), len(shots))
err = np.abs(np.array(found) - np.array(shots))
print("max error ms", err.max() * 1000)
assert err.max() < 0.005
md = compute_motion(str(p), b.time, found[-1] + 0.5)
conf = visual_confidence(found, md)
print("visual conf", [round(c, 2) for c in conf])
tr = track_shooter(str(p), b.time, found[-1], (200 / 1280 - 0.03, 500 / 720 - 0.05, 0.06, 0.1))
print("trace pts", len(tr), tr[0], tr[-1])
print("OK")
