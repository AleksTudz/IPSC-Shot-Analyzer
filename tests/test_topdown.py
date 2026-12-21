"""Top-down (drone) tracking: stays on the shooter with the RO close behind.   python tests/test_topdown.py

Synthetic drone view: gravel, a light-shirted shooter and a red-shirted RO 1-2 body lengths behind,
long shadows, slow camera drift, video compression. The box is drawn mid-run; the trace must cover
the whole stage (backwards to the start, forwards to the end) without swapping to the RO, and the
first movement (the draw) must be found."""
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import topdown_track as T          # noqa: E402
from ipsc.media import ffmpeg_exe            # noqa: E402

W, H, FPS, DUR = 1280, 720, 24, 12.0
START, RUN = 3.0, 3.4          # draw at 3.0 s, starts running at 3.4 s


def shooter_pos(t):
    if t < RUN:
        return np.array([1000.0, 560.0])
    s = min(1.0, (t - RUN) / 6.0)
    pts = np.array([[1000, 560], [700, 600], [450, 420], [380, 200]], float)
    seg = min(2, int(s * 3))
    f = s * 3 - seg
    return pts[seg] * (1 - f) + pts[seg + 1] * f


def ro_pos(t):                                  # follows 0.8 s behind, offset sideways
    return shooter_pos(max(0.0, t - 0.8)) + np.array([45.0, 40.0])


def person(img, c, shirt, arm=0.0):
    x, y = int(c[0]), int(c[1])
    cv2.ellipse(img, (x - 28, y + 14), (34, 10), 20, 0, 360, (40, 38, 36), -1)        # long shadow
    cv2.ellipse(img, (x, y + 8), (12, 18), 0, 0, 360, (70, 110, 150), -1)              # tan trousers
    cv2.ellipse(img, (x, y - 6), (16, 12), 0, 0, 360, shirt, -1)                       # shoulders / shirt
    cv2.circle(img, (x, y - 8), 7, (60, 60, 60), -1)                                   # head / cap
    if arm > 0:                                                                        # arms out (draw)
        cv2.line(img, (x, y - 6), (x + int(26 * arm), y - 10), shirt, 5)


def make(path):
    rng = np.random.default_rng(5)
    ground = rng.integers(70, 120, (H + 80, W + 80, 3), dtype=np.uint8)
    ground = cv2.GaussianBlur(ground, (0, 0), 1.2)
    cv2.rectangle(ground, (500, 300), (560, 700), (60, 90, 140), -1)                  # a wooden wall
    proc = subprocess.Popen([ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "30",
                             "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for k in range(int(DUR * FPS)):
        t = k / FPS
        ox, oy = int(40 + 12 * np.sin(t / 3)), int(40 + 8 * np.cos(t / 4))              # drone drift
        img = ground[oy:oy + H, ox:ox + W].copy()
        person(img, ro_pos(t), (40, 40, 200))                                         # RO: red shirt
        arm = float(np.clip((t - START) / 0.3, 0, 1))
        person(img, shooter_pos(t), (215, 215, 220), arm)                             # shooter: light top
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()


out = Path(__file__).parent / "testdata"
out.mkdir(exist_ok=True)
v = out / "drone.mp4"
make(v)
t_box = 6.0                                   # box drawn mid-run, where they're apart
c = shooter_pos(t_box)
seed = ((c[0] - 22) / W, (c[1] - 30) / H, 44 / W, 60 / H)
sizes = []
pts = T.track_topdown(str(v), 1.0, DUR - 0.2, seed, seed_t=t_box, sizes=sizes)
err = [np.hypot(x * W - shooter_pos(t)[0], y * H - shooter_pos(t)[1]) for t, x, y in pts]
err_ro = [np.hypot(x * W - ro_pos(t)[0], y * H - ro_pos(t)[1]) for t, x, y in pts]
print(f"trace {pts[0][0]:.1f}-{pts[-1][0]:.1f} s; distance to shooter: median {np.median(err):.0f}px, "
      f"worst {max(err):.0f}px; frames closer to the RO than the shooter: "
      f"{sum(e1 > e2 for e1, e2 in zip(err, err_ro))}/{len(pts)}")
assert pts[0][0] <= 2.0 and pts[-1][0] >= DUR - 1.0, "whole stage, forwards and backwards"
assert np.median(err) < 15 and max(err) < 40, "stays on the shooter"
# ---- a second scene: the RO wearing almost exactly the same colour --------------------------
def make_close(path, shooter_shirt, ro_shirt):
    rng = np.random.default_rng(5)
    g = rng.integers(70, 120, (H + 80, W + 80, 3), dtype=np.uint8)
    g = cv2.GaussianBlur(g, (0, 0), 1.2)
    cv2.rectangle(g, (500, 300), (560, 700), (60, 90, 140), -1)
    proc = subprocess.Popen([ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "30",
                             "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for k in range(int(DUR * FPS)):
        t = k / FPS
        ox, oy = int(40 + 12 * np.sin(t / 3)), int(40 + 8 * np.cos(t / 4))
        img = g[oy:oy + H, ox:ox + W].copy()
        person(img, ro_pos(t), ro_shirt)
        person(img, shooter_pos(t), shooter_shirt, float(np.clip((t - START) / 0.3, 0, 1)))
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()


v2 = out / "drone_close.mp4"
make_close(v2, (96, 120, 104), (104, 126, 112))      # muted olive, eight units apart
c2 = shooter_pos(t_box)
seed2 = ((c2[0] - 22) / W, (c2[1] - 30) / H, 44 / W, 60 / H)
pts2 = T.track_topdown(str(v2), 1.0, DUR - 0.2, seed2, seed_t=t_box, sizes=[])
err2 = [np.hypot(x * W - shooter_pos(t)[0], y * H - shooter_pos(t)[1]) for t, x, y in pts2]
ro2 = [np.hypot(x * W - ro_pos(t)[0], y * H - ro_pos(t)[1]) for t, x, y in pts2]
swaps = sum(a > b for a, b in zip(err2, ro2))
print(f"RO in nearly the same colour: median {np.median(err2):.0f}px, worst {max(err2):.0f}px, "
      f"frames on the RO: {swaps}/{len(pts2)}")
assert np.median(err2) < 25 and swaps == 0, "must not swap to someone dressed alike"

m = T.movement_start(str(v), pts, sizes[0])
print(f"first movement found at {m:.2f} s (draw at {START:.2f} s, running from {RUN:.2f} s)")
assert m is not None and START - 0.05 <= m <= START + 0.3
print("OK")
