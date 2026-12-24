"""A split that has just landed must still be readable.

The newest row used to slide half a row down, dim to a third and sit behind a solid red band
while it landed. In the preview that was nearly invisible, because scrubbing drops most frames
and the pulse lasts a couple of hundred milliseconds. An export renders every frame, so each
split put a red slab across the top row for six or seven frames running, with its own number
half hidden behind and below it - the one split you actually want to read.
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

W, H, FPS, SECS = 640, 360, 30, 22
SHOTS = [6.0 + 0.8 * k for k in range(12)]
BEEP = 5.0


def px(img: QImage) -> np.ndarray:
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :3].copy()


with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "run.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=8)
    wr.send(None)
    grey = np.full((H, W, 3), 120, np.uint8)
    for _ in range(FPS * SECS):
        wr.send(np.ascontiguousarray(grey))
    wr.close()
    info = probe(clip)

    sh = Shooter("Aleks", "Tudzarovski")
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 20, 4, 0, 11.0
    pr = Project(mode="hud", stage_name="Landing", tracks=[Track(video_path=clip, shooter=sh)])
    pr.export.splits_anim = True          # the setting this is all about
    t = pr.tracks[0]
    t.beep_time = BEEP
    t.set_shots(SHOTS)
    t.stop_time = SHOTS[-1] + 0.5
    comp = Composer(pr, [info])
    frame = np.full((info.height, info.width, 3), 120, np.uint8)

    # every frame across a landing, as an export renders them
    land = SHOTS[6] - BEEP
    taus = [land + n / FPS for n in range(-1, 10)]
    shots_of = []
    for tau in taus:
        img = px(comp.compose(float(tau), [frame]))
        ih, iw = img.shape[:2]
        col = img[:, int(iw * 0.015):int(iw * 0.16)]
        # the newest row sits at the top of the list
        band = col[int(ih * 0.20):int(ih * 0.30)].astype(np.int16)
        red = float((band[:, :, 2] - np.maximum(band[:, :, 1], band[:, :, 0])).clip(0).mean())
        bright = float(band.max())
        shots_of.append((round(tau - land, 3), red, bright))

    worst = max(r for _, r, _ in shots_of)
    print(f"redness over the newest row across {len(taus)} frames of a landing: "
          f"worst {worst:.2f}, mean {np.mean([r for _, r, _ in shots_of]):.2f}")
    assert worst < 6.0, (
        f"a red band is being laid over the newest split as it lands (redness {worst:.2f}); "
        f"in an export that is on screen for several frames running")

    # and the number must be legible on every one of those frames, not faded away
    dimmest = min(b for _, _, b in shots_of)
    print(f"dimmest the row's own pixels get while landing: {dimmest:.0f}/255")
    assert dimmest > 120, f"the newest split fades to {dimmest:.0f}/255 while it lands"
    print("the split you most want to read stays readable the whole way in")
