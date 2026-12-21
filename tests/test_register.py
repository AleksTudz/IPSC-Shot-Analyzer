"""Ghost overlay: two videos of the same bay, filmed from different spots, must line up exactly.
python tests/test_register.py

Synthetic bay (gravel, walls, barrels) filmed twice: run 2's camera is rotated 4°, 7 % closer,
shifted, and drifts during the run; different people move in each. The bay of run 2 must land
on run 1's within a few pixels, every frame."""
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import register                    # noqa: E402
from ipsc.media import ffmpeg_exe            # noqa: E402

W, H, FPS, DUR = 1280, 720, 24, 8.0
rng = np.random.default_rng(3)
bay = cv2.GaussianBlur(rng.integers(60, 140, (H, W, 3), dtype=np.uint8), (0, 0), 0.8)
for _ in range(60):                                           # stones / clutter = fixed features
    c = (int(rng.integers(0, W)), int(rng.integers(0, H)))
    cv2.circle(bay, c, int(rng.integers(3, 9)), tuple(int(v) for v in rng.integers(20, 230, 3)), -1)
for x0, y0, x1, y1 in ((300, 120, 320, 600), (320, 580, 900, 600), (900, 200, 915, 600)):
    cv2.rectangle(bay, (x0, y0), (x1, y1), (60, 110, 170), -1)          # wooden walls
cv2.circle(bay, (650, 330), 70, (150, 170, 190), -1)                    # mound


def cam2(t):          # run 2's camera relative to run 1's (normalised): rotation, zoom, shift, drift
    a = np.deg2rad(4 + 0.8 * np.sin(t))
    s = 1.07 + 0.01 * np.sin(t / 2)
    c, si = np.cos(a) * s, np.sin(a) * s
    A = np.array([[c, -si * H / W, 0], [si * W / H, c, 0], [0, 0, 1]])
    return np.array([[1, 0, 0.53 + 0.01 * np.sin(t)], [0, 1, 0.47], [0, 0, 1]]) @ A @ \
        np.array([[1, 0, -0.5], [0, 1, -0.5], [0, 0, 1]])


def video(path, cam, people_offset):
    p = subprocess.Popen([ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "22", "-pix_fmt", "yuv420p", str(path)],
                         stdin=subprocess.PIPE)
    S = np.diag([W, H, 1.0])
    for k in range(int(DUR * FPS)):
        t = k / FPS
        img = bay.copy()
        x = int(200 + 100 * t + people_offset)                           # a person crossing the bay
        cv2.ellipse(img, (x, 400), (14, 20), 0, 0, 360, (220, 220, 225), -1)
        cv2.ellipse(img, (x + 40, 440), (14, 20), 0, 0, 360, (40, 40, 200), -1)
        p.stdin.write(cv2.warpPerspective(img, S @ cam(t) @ np.linalg.inv(S), (W, H),
                                          borderMode=cv2.BORDER_REFLECT).tobytes())
    p.stdin.close()
    p.wait()


out = Path(__file__).parent / "testdata"
out.mkdir(exist_ok=True)
v1, v2 = out / "bay_run1.mp4", out / "bay_run2.mp4"
video(v1, lambda t: np.eye(3), 0)
video(v2, cam2, 250)
al = register.align(str(v1), str(v2))
grid = np.array([[x, y, 1] for x in np.linspace(0.15, 0.85, 8) for y in np.linspace(0.15, 0.85, 8)]).T
worst = 0.0
for t in (0.5, 2.5, 4.5, 6.5, 7.5):
    a = al.at(t, t) @ grid
    b = np.linalg.inv(cam2(t)) @ grid
    e = np.hypot((a[0] / a[2] - b[0] / b[2]) * 1920, (a[1] / a[2] - b[1] / b[2]) * 1080)
    worst = max(worst, float(e.max()))
print(f"{al.inliers} matching bay points; run 2's bay lands within {worst:.1f} px (1080p) of run 1's at every check")
assert worst < 4.0
print("OK")
