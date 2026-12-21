"""Synthetic range recording for the learning test: your shots (sharp, bright), shots from
neighbouring bays (duller, reverberant, but just as loud after the camera's auto-gain) and steel
pings after some hits. Simple rules count all of them; the learned model should not."""
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ipsc.media import ffmpeg_exe  # noqa: E402

SR = 48000


def make(out: Path, seed=1, dur=14.0, beep=1.5):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    a = rng.normal(0, 0.005, n)
    a += 0.015 * np.sin(2 * np.pi * rng.uniform(30, 60) * np.arange(n) / SR)          # wind rumble
    b0, b1 = int(beep * SR), int((beep + 0.4) * SR)
    a[b0:b1] += 0.3 * np.sin(2 * np.pi * rng.uniform(2500, 3500) * np.arange(b1 - b0) / SR)
    # own shots: strings of 2-4 with 0.18-0.30 s splits, transitions 0.8-1.6 s
    shots, t = [], beep + rng.uniform(0.7, 1.1)
    while t < dur - 1.5:
        for _ in range(int(rng.integers(2, 5))):
            shots.append(t)
            t += rng.uniform(0.18, 0.30)
        t += rng.uniform(0.8, 1.6)
    lp = signal.butter(4, 1800, "low", fs=SR, output="sos")

    def burst(L, tau):
        return rng.normal(0, 1, L) * np.exp(-np.arange(L) / (tau * SR))

    def add(t0, x):
        i = int(t0 * SR)
        j = min(n, i + len(x))
        a[i:j] += x[: j - i]
    for s in shots:
        add(s, 0.9 * burst(int(0.12 * SR), 0.010))
    # neighbouring bays: muffled + reverb, normalised to a similar peak level by the camera's AGC
    fakes = []
    for _ in range(int(rng.integers(5, 8))):
        tf = rng.uniform(beep + 0.5, dur - 1.0)
        if min(abs(tf - s) for s in shots) < 0.12:
            continue
        x = signal.sosfilt(lp, burst(int(0.35 * SR), 0.06))
        x = 0.9 * rng.uniform(0.8, 1.05) * x / np.abs(x).max()
        add(tf, x)
        fakes.append(tf)
    # steel pings 60-150 ms after some hits
    for s in shots:
        if rng.random() < 0.35:
            tp = s + rng.uniform(0.06, 0.15)
            L = int(0.5 * SR)
            f0 = rng.uniform(1500, 2800)
            ping = np.sin(2 * np.pi * f0 * np.arange(L) / SR) * np.exp(-np.arange(L) / (0.12 * SR))
            ping[:int(0.002 * SR)] += burst(int(0.002 * SR), 0.001)
            add(tp, 0.55 * ping)
            fakes.append(tp)
    a = np.clip(a, -1, 1)
    wav = out.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())
    silent = out.with_suffix(".silent.mp4")
    vw = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), 30, (640, 360))
    for fi in range(int(dur * 30)):
        img = np.full((360, 640, 3), (60, 100, 70), np.uint8)
        u = np.clip((fi / 30 - beep) / (dur - beep - 1), 0, 1)
        cv2.circle(img, (int(80 + 480 * u), int(250 - 100 * np.sin(u * np.pi))), 14, (40, 40, 160), -1)
        vw.write(img)
    vw.release()
    subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    silent.unlink(); wav.unlink()
    return beep, sorted(shots), sorted(fakes)
