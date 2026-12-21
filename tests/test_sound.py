"""Preview sound: right samples at the right moment, engine fallback, test tone.  python tests/test_sound.py

No sound card here, so a simulated PortAudio device runs the real callback on its own thread and
records when each buffer would reach the speaker."""
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["XDG_DATA_HOME"]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

RATE, LAT = 48000, 0.040
heard = []          # (wall time the first sample is heard, samples)


class FakeStream:
    def __init__(self, samplerate, channels, dtype, latency, callback, device=None):
        FakeStream.device = device
        self.cb, self.ch, self.active, self.latency = callback, channels, False, LAT

    def start(self):
        self.active = True

        def run():
            t_dev = 1000.0                                   # device clock with its own origin
            off = time.perf_counter() - t_dev
            due = time.perf_counter()
            while self.active:                           # a real card takes samples at exactly RATE
                out = np.zeros((480, self.ch), np.float32)
                cur = due - off
                info = types.SimpleNamespace(outputBufferDacTime=cur + LAT, currentTime=cur)
                self.cb(out, 480, info, None)
                heard.append((cur + LAT + off, out[:, 0].copy()))
                due += 480 / RATE
                time.sleep(max(0.0, due - time.perf_counter()))
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.active = False

    def close(self):
        pass


sd = types.ModuleType("sounddevice")
DEVICES = [{"name": "Speakers (Test)", "hostapi": 0, "max_output_channels": 2, "default_samplerate": RATE},
           {"name": "Microphone", "hostapi": 0, "max_output_channels": 0, "default_samplerate": RATE},
           {"name": "Headphones", "hostapi": 0, "max_output_channels": 2, "default_samplerate": RATE},
           {"name": "Headphones", "hostapi": 1, "max_output_channels": 2, "default_samplerate": 44100},
           {"name": "Speakers (Realtek(R) High Defin", "hostapi": 1, "max_output_channels": 2,
            "default_samplerate": 44100}]                                     # MME cuts names at 31 characters
APIS = ["Windows WASAPI", "MME"]


def _query(device=None, kind=None):
    if device is None and kind is None:
        return DEVICES
    return DEVICES[device if device is not None else 0]


sd.query_devices = _query
sd.query_hostapis = lambda i: {"name": APIS[i]}
sd.OutputStream = FakeStream
sys.modules["sounddevice"] = sd

from ipsc.media import AUDIO_SR            # noqa: E402
from ipsc.ui import audio as A             # noqa: E402

clip = np.zeros(10 * AUDIO_SR, np.float32)
clip[int(3.25 * AUDIO_SR):int(3.25 * AUDIO_SR) + 24] = 0.5       # click at 3.25 s in the video


def when_heard():
    for t, buf in heard:
        k = np.flatnonzero(np.abs(buf) > 0.25)
        if k.size:
            return t + k[0] / RATE
    return None


# 1. click at video time 3.25 s, play pressed at video time 3.0 s -> heard 0.25 s after pressing
p = A.AudioPlayback()
p.start([(clip, 3.0, 1.0)])
pressed = p.mixer.t0
time.sleep(0.6)
assert p.engine and p.engine.name == "PortAudio" and p.engine.ok(), p.describe()
dt = when_heard() - pressed
assert abs(dt - 0.25) < 0.003, dt
print(f"PortAudio engine ({p.describe()}): click heard {dt * 1000:.1f} ms after play (expected 250)")

# 2. pause -> silence; play again elsewhere -> follows the new position
p.stop()
heard.clear()
time.sleep(0.2)
assert all(np.abs(b).max() == 0 for _, b in heard), "silent while paused"
p.start([(clip, 3.15, 1.0)])
pressed = p.mixer.t0
time.sleep(0.4)
dt = when_heard() - pressed
assert abs(dt - 0.10) < 0.003, dt
print(f"pause = silence; resumed at 3.15 s -> click {dt * 1000:.1f} ms later (expected 100)")

# 3. two shooters mixed, end-screen silence
m = A.Mixer()
m.set([(clip, 3.20, 1.0), (clip, 3.10, 1.0)], 0.12, 100.0)
x = m.render(int(0.3 * RATE), 100.0, RATE)[:, 0]
hits = np.flatnonzero(np.abs(x) > 0.25) / RATE
assert abs(hits[0] - 0.05) < 0.002 and hits.max() < 0.12, hits
print("mixer: both tracks, silence after the end-screen point")

# 3b. full-quality stereo copy at the card's rate is played sample for sample (no conversion)
hq = (np.random.default_rng(1).normal(0, 3000, (10 * RATE, 2))).astype(np.int16)
m.set([(hq, 2.0, 1.0, RATE)], None, 100.0)
y = m.render(RATE, 100.0, RATE)
assert np.array_equal(y, np.clip(hq[2 * RATE:3 * RATE].astype(np.float32) / 32768.0, -1, 1)), "bit-exact"
print("full-quality stereo copy: played sample for sample, both channels")

# 4. test tone
heard.clear()
ok, rep = p.test_tone(lambda s: time.sleep(s))
assert ok and any(np.abs(b).max() > 0.2 for _, b in heard), rep
p.close()
print("test tone:", rep)

# 5. PortAudio missing -> Qt engine tried -> clear error when there's no device either
del sys.modules["sounddevice"]
sys.modules["sounddevice"] = None                     # import fails
from PySide6.QtWidgets import QApplication           # noqa: E402
app = QApplication.instance() or QApplication([])
p2 = A.AudioPlayback()
p2.start([(clip, 0.0, 1.0)])
print("no PortAudio, no device:", p2.describe())
assert p2.engine is not None or ("No sound output" in p2.error and len(p2.tried) == 2)
log = (Path(os.environ["XDG_DATA_HOME"]) / "IPSC Shot Analyzer" / "audio.log").read_text()
assert "PortAudio" in log and "test tone: OK" in log
print("audio.log written")
# Settings ▸ Sound: the output list and picking another output
sys.modules["sounddevice"] = sd
outs = A.list_output_devices()
assert isinstance(outs, list) and all(isinstance(n, str) for n, _ in outs), outs
assert A._pa_indices(sd, "Headphones") == [2, 3], "WASAPI first, then MME"
assert A._pa_indices(sd, "Speakers (Realtek(R) High Definition Audio)") == [4], "long name matches MME's cut name"
assert A._pa_indices(sd, "Headphones (Windows WASAPI)") == [2, 3], "older saved label still works"
assert A._pa_indices(sd, "HDMI") == []
pb2 = A.AudioPlayback()
pb2.set_device("Headphones")
ok, rep = pb2.test_tone(lambda sec: time.sleep(sec))
assert ok and FakeStream.device == 2, (rep, FakeStream.device)
# WASAPI refuses -> the same output through MME
real = FakeStream.__init__
def picky(self, samplerate, channels, dtype, latency, callback, device=None):
    if device == 2:
        raise RuntimeError("WASAPI: invalid sample rate")
    real(self, samplerate, channels, dtype, latency, callback, device)
FakeStream.__init__ = picky
pb3 = A.AudioPlayback()
pb3.set_device("Headphones")
ok, rep = pb3.test_tone(lambda sec: time.sleep(sec))
assert ok and FakeStream.device == 3 and pb3.rate() == 44100, (rep, FakeStream.device)
FakeStream.__init__ = real
print("device choice OK")
# no static: with the sound card's timing jittering by a few ms per block (as on Windows), the
# sound must still come out as one continuous wave, not blocks with a jump at every seam
mx = A.Mixer()
sine = (np.sin(2 * np.pi * 440 * np.arange(RATE * 3) / RATE) * 12000).astype(np.int16)
sine2 = np.stack([sine, sine], axis=1)
t0 = 1000.0
mx.set([(sine2, 0.5, 1.0, RATE)], None, t0)
rng = np.random.default_rng(1)
blocks, wall = [], t0
for k in range(150):                                   # 1.5 s in 10 ms blocks
    blocks.append(mx.render(480, wall + rng.uniform(-0.004, 0.004), RATE)[:, 0])
    wall += 0.010
out = np.concatenate(blocks)
step = np.abs(np.diff(out)).max()
limit = 2 * np.pi * 440 / RATE * 12000 / 32768 * 1.05     # largest step of a clean 440 Hz sine
assert step <= limit and mx.resyncs == 0, (step, limit, mx.resyncs)
# a real drift (picture moved on by 0.2 s) still re-syncs
mx.render(480, wall + 0.2, RATE)
assert mx.resyncs == 1
print("continuous wave despite timing jitter: largest step", round(float(step), 4), "(clean sine", round(limit, 4), ")")
print("OK")
os._exit(0)
