"""The splits panel holds one place from the first frame to the last.

It was taking part in two animations that move a whole element. The intro slides the furniture
along the top of the picture into place, and the panel begins inside that band, so it slid in
with everything else; and a second pass replayed that same slide over the entire panel every
time a split landed. Between them the box retracted and reappeared once per shot, which is
unreadable and is not what an accumulating list should do - the list stays put, and the splits
animate into it.

This is only visible while a run is playing, so the clip here is long enough for one.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer  # noqa: E402

W, H, FPS, SECS = 640, 360, 25, 30


def px(img: QImage) -> np.ndarray:
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :3].copy()


with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "run.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=8)
    wr.send(None)
    mid = np.full((H, W, 3), 150, np.uint8)          # flat, so only the overlay shows up
    for _ in range(FPS * SECS):
        wr.send(np.ascontiguousarray(mid))
    wr.close()
    info = probe(clip)

    sh = Shooter("Aleks", "Tudzarovski")
    sh.club, sh.discipline = "S:t Eskils skyttar", "Optics"
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 17, 4, 0, 15.5
    pr = Project(mode="hud", stage_name="Jingle All the Steel", tracks=[Track(video_path=clip, shooter=sh)])
    pr.match_name, pr.stage_no = "Smedjans X-mas", "3"
    pr.export.splits_anim = True                      # the animation that used to move the box
    pr.export.intro_hud = "slide"
    pr.export.intro_ms = 1500
    t = pr.tracks[0]
    t.beep_time = 5.0
    t.set_shots([6.5 + 0.9 * k for k in range(14)])   # a split every 0.9 s, well spaced out
    t.stop_time = 19.5

    comp = Composer(pr, [info])
    frame = np.full((info.height, info.width, 3), 150, np.uint8)
    el = [e for e in pr.theme.elements if e.kind == "splits_list"][0]
    print(f"panel at x={el.x}, y={el.y}, rows={el.params.get('rows')}; composed {comp.W}x{comp.H}")

    lo, _act, hi = comp.tau_range()
    boxes, seen = {}, 0
    for tau in np.arange(lo, min(hi, 14.0), 0.25):
        img = px(comp.compose(float(tau), [frame]))
        ih, iw = img.shape[:2]
        # Look only at the panel's own column: the shot timeline runs the full width just
        # above it and slides in during the intro, so a wider window measures that instead.
        win = img[int(ih * 0.150):int(ih * 0.60), int(iw * 0.015):int(iw * 0.125)]
        g = win.mean(axis=2)
        dark = g < 70
        if dark.sum() < 200:
            continue
        ys, xs = np.nonzero(dark)
        box = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
        boxes.setdefault(box, []).append(round(float(tau), 2))
        seen += 1

    assert seen > 20, f"only {seen} frames had a panel to measure"
    if len(boxes) != 1:
        lines = "\n".join(f"    {b}  at tau {v[:6]}{'…' if len(v) > 6 else ''}"
                          for b, v in sorted(boxes.items(), key=lambda kv: -len(kv[1])))
        raise AssertionError(f"the panel took {len(boxes)} different shapes:\n{lines}")
    box = next(iter(boxes))
    print(f"panel steady at x={box[0]}..{box[2]}, y={box[1]}..{box[3]} across {seen} frames")
    print("splits panel: one place, first frame to last, with splits landing in it")
