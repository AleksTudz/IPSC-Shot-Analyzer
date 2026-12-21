"""Generate a synthetic top-down stage video with a known beep and known shot times."""
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ipsc.media import ffmpeg_exe  # noqa: E402

SR = 48000
FPS = 30
W, H = 1280, 720
DUR = 12.0


def make(out: Path, beep=2.0, shots=(2.85, 3.11, 3.33, 4.52, 4.71, 4.90, 6.05, 6.27, 7.80, 8.01),
         path_offset=0.0, seed=1):
    rng = np.random.default_rng(seed)
    n = int(DUR * SR)
    a = rng.normal(0, 0.004, n)  # background noise
    # wind rumble
    a += 0.02 * np.sin(2 * np.pi * 40 * np.arange(n) / SR)
    # beep 3.1 kHz, 400 ms
    b0, b1 = int(beep * SR), int((beep + 0.4) * SR)
    t = np.arange(b1 - b0) / SR
    a[b0:b1] += 0.35 * np.sin(2 * np.pi * 3100 * t)

    def bang(t0, amp):
        i = int(t0 * SR)
        L = int(0.12 * SR)
        env = np.exp(-np.arange(L) / (0.012 * SR))
        burst = rng.normal(0, 1, L) * env * amp
        a[i:i + L] += burst[: max(0, min(L, n - i))]
        # berm echo
        j = i + int(0.035 * SR)
        a[j:j + L] += (burst * 0.25)[: max(0, min(L, n - j))]

    for s in shots:
        bang(s, 0.9)
    bang(5.5, 0.05)   # shot from a neighbouring bay (quiet) – should be ignored
    a = np.clip(a, -1, 1)
    wav = out.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())

    silent = out.with_suffix(".silent.mp4")
    vw = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for fi in range(int(DUR * FPS)):
        tt = fi / FPS
        img = np.full((H, W, 3), (70, 110, 80), np.uint8)
        # bays / walls
        cv2.rectangle(img, (100, 80), (1180, 640), (200, 200, 200), 4)
        for x in (400, 700, 950):
            cv2.line(img, (x, 80), (x, 420), (200, 200, 200), 6)
        # shooter path
        u = np.clip((tt - beep) / 8.0, 0, 1)
        cx = int(200 + 900 * u + 40 * np.sin(u * 9 + path_offset))
        cy = int(500 - 200 * np.sin(u * np.pi) + path_offset * 30)
        cv2.circle(img, (cx, cy), 28, (40, 40, 160), -1)
        cv2.circle(img, (cx, cy), 12, (30, 30, 30), -1)
        if any(0 <= tt - s < 1.0 / FPS for s in shots):
            cv2.circle(img, (cx + 40, cy - 30), 18, (230, 250, 255), -1)  # muzzle flash
        vw.write(img)
    vw.release()
    subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", str(silent), "-i", str(wav),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)],
                   check=True)
    silent.unlink(); wav.unlink()
    return beep, list(shots)


if __name__ == "__main__":
    d = Path(sys.argv[1] if len(sys.argv) > 1 else "testdata")
    d.mkdir(exist_ok=True)
    print(make(d / "shooter1.mp4"))
    print(make(d / "shooter2.mp4", beep=1.4, shots=(2.10, 2.38, 2.60, 3.95, 4.20, 4.41, 5.70, 5.95, 7.30, 7.55),
               path_offset=0.8, seed=2))
