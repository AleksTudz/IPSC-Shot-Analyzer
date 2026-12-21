"""Synthetic head-cam (HUD) clip: real shots with muzzle flip, plus equally loud 'fake' bangs from
other bays while the gun is still or swinging sideways. The camera shakes and pans throughout."""
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ipsc.media import ffmpeg_exe  # noqa: E402

SR = 48000


def make(out: Path, fps=60, W=1280, H=720, dur=9.0, beep=1.0,
         shots=(1.85, 2.10, 2.31, 3.40, 3.62, 3.83, 5.10, 5.30, 6.60, 6.83, 7.05, 7.26),
         fakes=(2.75, 4.40, 5.80, 7.70),          # loud bangs from other bays
         swing=((2.5, 3.2), (4.2, 4.9), (5.5, 6.3)),  # gun moving sideways between arrays
         seed=3, recoil_px=70,
         gear=(),                                 # (time, dB below a shot): holster/mag/hand noises
         bobs=()):                                # times the gun moves up and down WITHOUT firing
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    a = rng.normal(0, 0.004, n)
    b0, b1 = int(beep * SR), int((beep + 0.4) * SR)
    a[b0:b1] += 0.35 * np.sin(2 * np.pi * 3000 * np.arange(b1 - b0) / SR)

    def bang(t0, amp):
        i = int(t0 * SR)
        L = int(0.12 * SR)
        burst = rng.normal(0, 1, L) * np.exp(-np.arange(L) / (0.012 * SR)) * amp
        a[i:i + L] += burst[: max(0, min(L, n - i))]
    for s in shots:
        bang(s, 0.9)
    for s in fakes:
        bang(s, 0.9)          # just as loud as a real shot
    for s, db in gear:
        i = int(s * SR)
        L = int(0.03 * SR)    # short sharp click, much quieter than a shot
        a[i:i + L] += rng.normal(0, 1, L) * np.exp(-np.arange(L) / (0.004 * SR)) * 0.9 * 10 ** (-db / 20)
    a = np.clip(a, -1, 1)
    wav = out.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())

    # textured world, larger than the frame so the camera can pan/shake over it
    world = rng.integers(60, 200, (H * 2, W * 2, 3), dtype=np.uint8)
    world = cv2.GaussianBlur(world, (0, 0), 6)
    for _ in range(120):
        x, y = int(rng.integers(0, W * 2)), int(rng.integers(0, H * 2))
        cv2.rectangle(world, (x, y), (x + int(rng.integers(20, 120)), y + int(rng.integers(40, 200))),
                      tuple(int(c) for c in rng.integers(30, 230, 3)), -1)

    # gun sprite: gloves, frame and slide with serrations, red-dot optic
    gw, gh = 260, H
    gun_tex = np.zeros((gh, gw, 3), np.uint8)
    gun_mask = np.zeros((gh, gw), np.uint8)
    glove = cv2.GaussianBlur(rng.integers(40, 110, (gh, gw, 3), dtype=np.uint8), (0, 0), 1.2)
    pts = np.array([[20, 170], [240, 170], [260, gh], [0, gh]])
    cv2.fillPoly(gun_mask, [pts], 255)
    gun_tex[:] = glove
    slide = np.array([[95, 20], [165, 20], [170, 200], [90, 200]])
    cv2.fillPoly(gun_tex, [slide], (32, 32, 36))
    cv2.fillPoly(gun_mask, [slide], 255)
    for yy in range(120, 190, 8):
        cv2.line(gun_tex, (92, yy), (168, yy), (70, 70, 75), 2)          # serrations
    cv2.rectangle(gun_tex, (110, 0), (150, 22), (20, 20, 22), -1)       # optic
    cv2.rectangle(gun_mask, (110, 0), (150, 22), 255, -1)
    cv2.circle(gun_tex, (130, 11), 3, (40, 40, 230), -1)

    def recoil(t):
        """Muzzle rise (px, positive = up) for the gun at time t."""
        up = 0.0
        for s in list(shots) + list(bobs):
            dt = t - s
            if 0 <= dt < 0.045:
                up = max(up, recoil_px * dt / 0.045)
            elif 0.045 <= dt < 0.20:
                up = max(up, recoil_px * (1 - (dt - 0.045) / 0.155))
        return up

    def gun_x(t):
        x = W * 0.5
        for a0, a1 in swing:
            if a0 <= t <= a1:
                x += 160 * np.sin(np.pi * (t - a0) / (a1 - a0))
        return x

    silent = out.with_suffix(".silent.mp4")
    vw = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    cam_x, cam_y = W * 0.5, H * 0.5
    for fi in range(int(dur * fps)):
        t = fi / fps
        # camera: slow pan + random shake + a small jolt at each real shot
        cam_x += 1.2 + rng.normal(0, 2.5)
        cam_y += rng.normal(0, 2.5)
        for s in shots:
            if 0 <= t - s < 1 / fps:
                cam_y -= 6
        cam_x = float(np.clip(cam_x, 0, W - 1))
        cam_y = float(np.clip(cam_y, 0, H - 1))
        img = world[int(cam_y):int(cam_y) + H, int(cam_x):int(cam_x) + W].copy()
        # gun + hands, lower centre
        gx, gy = int(gun_x(t)), int(H * 0.66 - recoil(t))
        # textured gun + gloved hands (≈20 % of frame width, like a real head cam)
        x0, y0 = gx - gun_tex.shape[1] // 2, gy - 110
        x1, y1 = x0 + gun_tex.shape[1], min(H, y0 + gun_tex.shape[0])
        if 0 <= x0 and x1 <= W:
            region = img[y0:y1, x0:x1]
            m = gun_mask[: y1 - y0, :, None]
            region[:] = np.where(m > 0, gun_tex[: y1 - y0], region)
        vw.write(img)
    vw.release()
    subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    silent.unlink(); wav.unlink()
    return beep, list(shots), list(fakes)


if __name__ == "__main__":
    print(make(Path(sys.argv[1] if len(sys.argv) > 1 else "hud_test.mp4")))
