"""Following the contents of a drawn box.

The old tracker matched the exact pixels that were in the box. Seen from above - or from off
to the side, which these clips often are - a shooter turns constantly, and a patch of someone
facing north matches the same person facing east hardly at all, so the trace let go and then
either sat on the ground or jumped to whatever scored best that second.

What does not change when somebody turns is what they are made of. These tests build a scene
with a coloured figure moving through it and check that the trace stays on them: through a
turn, past a second person, and while they stand still.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tempfile  # noqa: E402

import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402

from ipsc.box_track import model_of, scene_colours, sig_like, signature, track_box  # noqa: E402

W, H, FPS, N = 480, 270, 30, 90
rng = np.random.default_rng(11)
GRAVEL = rng.integers(96, 136, (H, W, 3)).astype(np.uint8)   # grey, textured, everywhere


def figure(f, x, y, w, h, body, cap):
    f[y:y + h, x:x + w] = body
    f[y:y + h // 3, x + w // 4:x + 3 * w // 4] = cap          # a cap, a smaller cluster


def clip(path, second=False, still_after=None):
    wr = imageio_ffmpeg.write_frames(path, (W, H), fps=FPS, quality=8)
    wr.send(None)
    for i in range(N):
        f = GRAVEL.copy()
        t = i / FPS
        x = 60 + i * 3 if (still_after is None or t < still_after) else 60 + int(still_after * FPS) * 3
        # the figure turns: it starts tall and narrow and ends short and wide, which is what
        # defeats patch matching and what colour proportions do not care about
        k = i / max(1, N - 1)
        w, h = int(14 + 10 * k), int(34 - 12 * k)
        figure(f, x, 120, w, h, (40, 40, 190), (210, 210, 210))
        if second:
            figure(f, 300, 60, 16, 30, (60, 170, 60), (200, 200, 200))   # someone else, green
        wr.send(np.ascontiguousarray(f[..., ::-1]))
    wr.close()
    return [(i / FPS, 60 + i * 3 if (still_after is None or i / FPS < still_after)
             else 60 + int(still_after * FPS) * 3) for i in range(N)]


def run(path, truth, **kw):
    box = (58 / W, 118 / H, 20 / W, 38 / H)
    pts = track_box(path, 0.0, N / FPS, box, seed_t=0.1, **kw)
    assert pts, "no trace at all"
    off = []
    for t, x, y in pts:
        want_x = min(truth, key=lambda p: abs(p[0] - t))[1] + 8      # figure centre
        off.append(abs(x * W - want_x))
    return pts, float(np.median(off)), float(np.max(off))


with tempfile.TemporaryDirectory() as d:
    # --- it holds a figure that turns while it moves -------------------------------------
    p1 = os.path.join(d, "turn.mp4")
    truth = clip(p1)
    pts, med, worst = run(p1, truth)
    assert med < 12, f"median miss {med:.0f} px"
    assert worst < 40, f"worst miss {worst:.0f} px"
    print(f"turning figure: {len(pts)} points, median miss {med:.0f} px, worst {worst:.0f} px")

    # --- a second person in the frame does not take the trace ----------------------------
    p2 = os.path.join(d, "two.mp4")
    truth2 = clip(p2, second=True)
    _pts, med2, worst2 = run(p2, truth2)
    assert med2 < 12 and worst2 < 60, f"median {med2:.0f}, worst {worst2:.0f}"
    print(f"second person present: median miss {med2:.0f} px, worst {worst2:.0f} px")

    # --- standing still is not a reason to wander off ------------------------------------
    p3 = os.path.join(d, "still.mp4")
    truth3 = clip(p3, still_after=1.0)
    _pts, med3, worst3 = run(p3, truth3)
    assert worst3 < 40, f"wandered while standing still: worst {worst3:.0f} px"
    print(f"standing still: median miss {med3:.0f} px, worst {worst3:.0f} px")

    # --- the size of the box comes back out, for the marker ------------------------------
    sizes = []
    track_box(p1, 0.0, N / FPS, (58 / W, 118 / H, 20 / W, 38 / H), seed_t=0.1, sizes=sizes)
    assert sizes and all(0.0 < s <= 1.0 for s in sizes), sizes[:5]
    print(f"box size reported for {len(sizes)} frames, median {float(np.median(sizes)):.3f}")

# --- the model ignores whatever the ground is made of -------------------------------------
frame = GRAVEL.copy()
figure(frame, 100, 120, 20, 34, (40, 40, 190), (210, 210, 210))
scene = scene_colours([frame])
m = model_of(frame, (96, 116, 28, 42), scene)
assert m is not None and m.max() > 0
bp = __import__("ipsc.box_track", fromlist=["likeness"]).likeness(frame, m)
on = float(bp[124:150, 104:116].mean())
off_ = float(bp[20:60, 20:60].mean())
assert on > off_ * 3, f"the figure scores {on:.0f} and bare gravel {off_:.0f}"
print(f"colour model: figure {on:.0f}, gravel {off_:.0f}")

# --- composition tells the same patch from a different one --------------------------------
flat = m.reshape(-1)
keep = np.argsort(flat)[::-1][:6]
same = sig_like(signature(frame[116:158, 96:124], m, keep),
                signature(frame[116:158, 96:124], m, keep))
other = sig_like(signature(frame[116:158, 96:124], m, keep),
                 signature(GRAVEL[20:62, 20:48], m, keep))
assert same > 0.9 and other < same * 0.8, f"same {same:.2f}, gravel {other:.2f}"
print(f"composition: itself {same:.2f}, a patch of gravel {other:.2f}")
