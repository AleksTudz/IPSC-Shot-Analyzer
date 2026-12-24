"""The fault lines are a hard limit: nothing outside them can be the shooter.

A competitor is always inside the fault lines - that is the rule they are shooting under - so
the trace never has to consider anything outside, whatever it looks like. This is the cheapest
and hardest constraint the tracker has: it rules out the berms, the spoil heaps and the next
bay along before any matching happens.

The decoy here is deliberately close - near enough that the distance leash would allow it -
and identical to the shooter. Only the fault line tells them apart.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv2  # noqa: E402
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402

from ipsc.box_track import track_box  # noqa: E402

W, H, FPS, SECS = 960, 544, 25, 7
SHOOTER = (300, 360)          # inside the fault lines
DECOY = (300, 500)            # 140px away - within the leash - but outside them
LINE_Y = 430                  # the fault line runs between the two
GONE_AT = 3.0

# the shooting area: a box round the shooter's side of the line
AREA = [(0.12, 0.25), (0.62, 0.25), (0.62, LINE_Y / H), (0.12, LINE_Y / H)]

rng = np.random.default_rng(11)


def figure(f, x, y, t):
    cv2.rectangle(f, (x - 13, y - 26), (x + 13, y + 26), (146, 190, 216), -1)
    cv2.circle(f, (x, y - 32), 9, (120, 150, 178), -1)


with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "bay.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=7)
    wr.send(None)
    for n in range(FPS * SECS):
        t = n / FPS
        f = (rng.normal(104, 13, (H, W, 3))).clip(40, 190).astype(np.uint8)
        # the decoy moves the whole time, so motion cannot rule it out either
        figure(f, int(DECOY[0] + 18 * np.sin(t * 2.0)), int(DECOY[1] + 9 * np.cos(t * 1.7)), t)
        if t < GONE_AT:
            figure(f, int(SHOOTER[0] + 15 * np.sin(t * 1.6)), int(SHOOTER[1] + 7 * np.cos(t * 1.1)), t)
        wr.send(np.ascontiguousarray(f[:, :, ::-1]))
    wr.close()

    box = ((SHOOTER[0] - 20) / W, (SHOOTER[1] - 40) / H, 40 / W, 80 / H)

    def ran(area):
        pts = track_box(clip, 0.0, float(SECS), box, seed_t=1.0, area=area)
        assert pts, "the tracker returned nothing"
        late = [(p[1] * W, p[2] * H) for p in pts if p[0] > GONE_AT + 1.0]
        near = [np.hypot(x - DECOY[0], y - DECOY[1]) for x, y in late]
        return float(min(near)) if near else 1e9

    free = ran(None)
    held = ran(AREA)
    print(f"without the fault lines: closest approach to the decoy {free:.0f}px")
    print(f"with them:               closest approach to the decoy {held:.0f}px")

    # The point of the test is that the line is what separates them, so it has to make a
    # difference here - if the leash alone already stopped it, this proves nothing.
    assert free < 60, (f"the decoy was not stolen even without the fault lines ({free:.0f}px), "
                       f"so this test is not exercising what it claims to")
    assert held > 110, f"the trace reached a decoy outside the fault lines ({held:.0f}px away)"
    print("the line decides: an identical, moving, nearby decoy outside it is never taken")
