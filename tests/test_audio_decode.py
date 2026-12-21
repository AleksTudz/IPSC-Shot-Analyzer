"""Audio decoding: no cancellation of out-of-step channels; faithful playback copy.
python tests/test_audio_decode.py"""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import detect                                         # noqa: E402
from ipsc.media import AUDIO_SR, ffmpeg_exe, load_audio, load_playback_audio   # noqa: E402

SR = 48000
rng = np.random.default_rng(4)
n = 6 * SR
left = rng.normal(0, 0.003, n).astype(np.float32)
for t in (1.0, 2.0, 2.3, 3.5, 4.4):                  # five shots
    i = int(t * SR)
    L = int(0.08 * SR)
    left[i:i + L] += (rng.normal(0, 1, L) * np.exp(-np.arange(L) / (0.01 * SR)) * 0.6).astype(np.float32)
right = -left + rng.normal(0, 0.003, n).astype(np.float32)        # second mic wired the other way round
d = Path(tempfile.mkdtemp())
wav = d / "s.wav"
pcm = np.stack([left, right], 1).astype(np.float32)
subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                "-c:a", "pcm_s16le", str(wav)], input=pcm.tobytes(), check=True)

naive = np.frombuffer(subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(wav), "-ac", "1", "-ar",
                                      str(AUDIO_SR), "-f", "f32le", "-"], capture_output=True).stdout, np.float32)
a = load_audio(str(wav))
found_naive = detect.detect_shots(naive, 0.5, None, detect.ShotParams())
found = detect.detect_shots(a, 0.5, None, detect.ShotParams())
print(f"out-of-step channels: plain averaging peak {np.abs(naive).max():.3f}, {len(found_naive)}/5 shots; "
      f"app's decoding peak {np.abs(a).max():.3f}, {len(found)}/5 shots")
assert np.abs(a).max() > 0.4 and len(found) == 5

b = load_playback_audio(str(wav), SR).astype(np.float32) / 32768.0
stored = np.frombuffer(subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(wav), "-f", "f32le", "-"],
                                      capture_output=True).stdout, np.float32).reshape(-1, 2)   # as recorded
err = b - stored[: len(b)]
snr = 10 * np.log10((stored ** 2).sum() / ((err ** 2).sum() + 1e-20))
print(f"playback copy: stereo {b.shape}, {snr:.0f} dB faithful to the recording")
assert b.shape[1] == 2 and snr > 60
print("OK")
