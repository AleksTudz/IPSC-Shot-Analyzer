"""The trace stays on a leash: losing the shooter must never hand it to the scenery.

Reported from a real stage: the box was drawn round the shooter at the bottom right, and the
marker ended up sitting on the sand pile in the middle of the bay. The cause was not the
colour model but the perimeter. Every frame the shooter was not found widened the search by
half again, with nothing capping it, so after about a second of misses the "perimeter" was the
entire frame - and distance was only a soft discount that never took a candidate below 0.35
of its score, so a big bright thing at the far edge still beat the acceptance threshold.

This builds exactly that situation: a shooter who disappears, and a large bright pile well
away from them. Losing them is acceptable. Walking off to the pile is not.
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
PILE = (720, 150)          # the bright sand pile, far from the shooter
PILE_R = 78
START = (210, 400)         # where the shooter is when the box is drawn
GONE_AT = 3.0              # they step behind cover here and are not seen again

rng = np.random.default_rng(7)

with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "bay.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=7)
    wr.send(None)
    for n in range(FPS * SECS):
        t = n / FPS
        # gravel: mid grey, noisy, so there is plenty of texture to be fooled by
        f = (rng.normal(104, 13, (H, W, 3))).clip(40, 190).astype(np.uint8)
        # The pile: pale warm sand. Crucially it is broken into person-sized lumps by the
        # shadow across it, so each lump passes the size filter and is a real candidate -
        # a single blob bigger than six times the shooter is thrown out before scoring,
        # which is why an earlier version of this test proved nothing.
        cv2.circle(f, PILE, PILE_R, (150, 196, 224), -1)
        cv2.circle(f, PILE, PILE_R, (120, 165, 196), 4)
        cv2.ellipse(f, PILE, (PILE_R, 22), 18, 0, 360, (86, 104, 120), -1)      # shadow band
        cv2.line(f, (PILE[0] - PILE_R, PILE[1] + 30), (PILE[0] + PILE_R, PILE[1] + 10),
                 (86, 104, 120), 11)
        if t < GONE_AT:
            # The shooter, dressed as the one in the report: a pale shirt, which is close
            # enough to pale sand that colour alone cannot tell them apart. That is the
            # situation the leash exists for.
            x = int(START[0] + 16 * np.sin(t * 1.6))
            y = int(START[1] + 7 * np.cos(t * 1.1))
            cv2.rectangle(f, (x - 13, y - 26), (x + 13, y + 26), (146, 190, 216), -1)
            cv2.circle(f, (x, y - 32), 9, (120, 150, 178), -1)
        wr.send(np.ascontiguousarray(f[:, :, ::-1]))
    wr.close()

    # the box the user draws, round the shooter, in normalised coordinates
    box = ((START[0] - 20) / W, (START[1] - 40) / H, 40 / W, 80 / H)
    pts = track_box(clip, 0.0, float(SECS), box, seed_t=1.0)
    assert pts, "the tracker returned nothing at all"

    xs = np.array([p[1] * W for p in pts])
    ys = np.array([p[2] * H for p in pts])
    to_pile = np.hypot(xs - PILE[0], ys - PILE[1])
    from_start = np.hypot(xs - START[0], ys - START[1])

    print(f"{len(pts)} points traced over {SECS}s")
    print(f"  closest the trace ever came to the pile: {to_pile.min():.0f}px "
          f"(the pile is {PILE_R}px across the radius)")
    print(f"  furthest it ever strayed from where the shooter was: {from_start.max():.0f}px")

    # It must never reach the pile, and never wander most of the way across the bay.
    assert to_pile.min() > PILE_R + 60, (
        f"the trace reached the sand pile - {to_pile.min():.0f}px from its centre")
    assert from_start.max() < 260, (
        f"the trace wandered {from_start.max():.0f}px from the shooter; it is supposed to "
        f"hold position when it cannot find them")

    # After they vanish it should sit still, not creep.
    late = [(p[1] * W, p[2] * H) for p in pts if p[0] > GONE_AT + 1.0]
    if late:
        lx = np.array([p[0] for p in late]); ly = np.array([p[1] for p in late])
        creep = float(np.hypot(lx.max() - lx.min(), ly.max() - ly.min()))
        print(f"  after they vanish, the trace moves {creep:.0f}px in total across "
              f"{len(late)} frames")
        assert creep < 130, f"the trace crept {creep:.0f}px after losing the shooter"
    print("leash holds: losing the shooter does not hand the trace to the scenery")
