"""The shooter is the one who runs: found without a box, and shown as stops and the way between."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2  # noqa: E402
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402

from ipsc import autofind, people  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402

assert people.close_detector() is not None, "the close-up person model must ship with the app"

W, H, FPS, SECS = 960, 540, 24, 11
rng = np.random.default_rng(5)
g = cv2.GaussianBlur(rng.normal(110, 45, (H, W)).astype(np.float32), (0, 0), 1.2)
GROUND = np.clip(np.stack([g, g, g * 1.03], 2), 0, 255).astype(np.uint8)


def body(f, x, y, shirt):
    x, y = int(x), int(y)
    cv2.ellipse(f, (x, y + 18), (11, 15), 0, 0, 360, (120, 90, 60), -1)
    cv2.ellipse(f, (x, y), (17, 14), 0, 0, 360, shirt, -1)
    cv2.circle(f, (x, y - 10), 7, (35, 35, 40), -1)


def shooter(t):
    """Waits, sprints 330 px in 1.8 s, stops, then a shorter move."""
    return np.interp(t, [0, 3, 4.8, 7, 8, 11], [180, 180, 510, 510, 640, 640]), 200


def official(t):
    """Walks further than the shooter ever does, but never runs."""
    return np.interp(t, [0, 11], [120, 700]), 400


with tempfile.TemporaryDirectory() as d:
    def film(name, runner=True):
        p = os.path.join(d, name)
        wr = imageio_ffmpeg.write_frames(p, (W, H), fps=FPS, quality=9)
        wr.send(None)
        for i in range(FPS * SECS):
            f = GROUND.copy()
            if runner:
                body(f, *shooter(i / FPS), (225, 215, 220))
                body(f, *official(i / FPS), (200, 40, 40))
            wr.send(np.ascontiguousarray(f))
        wr.close()
        return p

    # Drawn figures are not people to the detector, and rightly so: with it, nobody is found here.
    assert autofind.fastest(film("drawn.mp4"), 0.0, SECS) is None, "a shape is not a shooter"
    people.close_detector = lambda: None
    who = autofind.fastest(film("run.mp4"), 0.0, SECS)
    nobody = autofind.fastest(film("empty.mp4", False), 0.0, SECS)
cx, cy = (who["box"][0] + who["box"][2] / 2) * W, (who["box"][1] + who["box"][3] / 2) * H
x, y = shooter(who["t"])
print(f"fastest: {who['speed']:.0f} px/s at {who['at']:.1f} s; box {np.hypot(cx - x, cy - y - 8):.0f}px off")
assert abs(who["speed"] - 330 / 1.8) < 40 and 3.0 < who["at"] < 4.9
assert np.hypot(cx - x, cy - y - 8) < 20, "the box is not on the runner"
assert who["next"] < 0.6 * who["speed"]
assert nobody is None, "an empty stage has no shooter"

# --- a bystander who jumps about is not running ------------------------------
def tr(xs):
    return np.array([(k / 15, x, 300.0, 40, 60, 900) for k, x in enumerate(xs)])


k = np.arange(75)
runner = tr(np.clip((k - 20) * 6.0, 0, 200))                         # 90 px/s for a bit over two seconds
split = tr(np.where(k < 40, 100.0, 175.0) + np.sin(k))               # two people overlap, then part
flicker = tr(100.0 + 60.0 * (k // 4 % 2))                            # the middle of a group, back and forth
stroll = tr(k * 2.0)                                                 # 30 px/s
v = {n: autofind._top_speed(p)[0] for n, p in
     dict(runner=runner, split=split, flicker=flicker, stroll=stroll).items()}
print("speeds:", {n: round(q) for n, q in v.items()})
assert 80 < v["runner"] < 95 and 25 < v["stroll"] < 33
assert v["split"] < 20 and v["flicker"] < 40, "a jump of the outline was taken for a sprint"

# --- stops and legs --------------------------------------------------------
ts = np.arange(0, SECS, 1 / 24)
sway = rng.normal(0, 2.0, (len(ts), 2))
full = [(float(t), float((shooter(t)[0] + a) / W), float((shooter(t)[1] + b) / H)) for t, (a, b) in zip(ts, sway)]
tidy, stops = autofind.major(full, 60 / H, W / H)
print("stops:", [(round(a, 1), round(b, 1), round(sx * W)) for a, b, sx, _ in stops])
assert [round(q[2] * W / 10) for q in stops] == [18, 51, 64]
assert abs(stops[0][1] - 3.0) < 0.35 and abs(stops[1][0] - 4.8) < 0.35
assert [q[0] for q in tidy] == [q[0] for q in full], "the timing must not change"
length = [sum(np.hypot((b[1] - a[1]) * W, (b[2] - a[2]) * H) for a, b in zip(q, q[1:])) for q in (full, tidy)]
print(f"line length {length[0]:.0f}px as followed, {length[1]:.0f}px tidied; the real way is 460px")
assert length[1] < 500 < length[0]
off = max(np.hypot((a[1] - b[1]) * W, (a[2] - b[2]) * H) for a, b in zip(full, tidy))
assert off < 25, f"tidying moved the shooter {off:.0f}px from where they were"

lag = max(abs(b[1] - a[1]) * W for a, b in zip(full, tidy) if 3.6 < a[0] < 4.2)
assert lag < 12, f"the marker trails {lag:.0f}px behind a running shooter"
leap = [max(np.hypot((b[1] - a[1]) * W, (b[2] - a[2]) * H) for a, b in zip(q, q[1:])) for q in (full, tidy)]
print(f"biggest move in one frame: {330 / 1.8 / 24:.0f}px in fact, {leap[1]:.0f}px as shown")
assert leap[1] < 1.6 * 330 / 1.8 / 24, "the marker snaps into or out of a stop"

# they left at 3.0 s, whatever fidgeting before that may have looked like
assert abs(autofind.left_start(full, 60 / H, 3.5, W / H, 0.6) - 3.0) < 0.35
assert autofind.left_start(full, 60 / H, 3.5, W / H, 2.8) == 2.8

# a gap survives being tidied, and the followed trace is never lost
holed = [q for q in full if not 3.5 < q[0] < 4.2]
assert max(b[0] - a[0] for a, b in zip(autofind.major(holed, 60 / H, W / H)[0],
                                       autofind.major(holed, 60 / H, W / H)[0][1:])) > 0.6
t = Track(video_path="x.mp4", shooter=Shooter("A", "B"), trace_full=full, trace_size=60 / H)
t.show_trace(True)
assert len(t.trace_stops) == 3 and t.trace != full
back = Project.from_json(Project(tracks=[t]).to_json()).tracks[0]
assert back.trace_stops == t.trace_stops and back.trace_full == full
t.show_trace(False)
assert t.trace == full and not t.trace_stops
t.clear_trace()
assert not (t.trace or t.trace_full or t.trace_stops or t.trace_by)
print("the runner is found, and the way they went is stops and clean legs")
