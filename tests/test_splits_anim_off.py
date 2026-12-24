"""With "animate splits" switched off, the panel must look switched off.

The landing animation is driven by k: 1.0 the instant a split arrives, decaying to 0. Turning
the animation off pinned k to 1.0 instead of 0.0, which is not "no animation" but "permanently
part way through one" - a red bar across the top row, that row slid half a row down onto the
one below it, and dimmed to a third. It was there on every frame of every export.

The sibling test covers the animation switched ON, which is why this went unnoticed.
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

W, H, FPS, SECS = 640, 360, 25, 26


def px(img: QImage) -> np.ndarray:
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :3].copy()


def built(anim: bool, clip, info):
    sh = Shooter("Aleks", "Tudzarovski")
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 17, 4, 0, 15.5
    pr = Project(mode="hud", stage_name="Jingle All the Steel", tracks=[Track(video_path=clip, shooter=sh)])
    pr.match_name, pr.stage_no = "Smedjans X-mas", "3"
    pr.export.splits_anim = anim
    pr.export.intro_hud = "slide"
    pr.export.intro_ms = 1500
    t = pr.tracks[0]
    t.beep_time = 5.0
    t.set_shots([6.5 + 0.9 * k for k in range(12)])
    t.stop_time = 18.0
    return Composer(pr, [info])


with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "run.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=FPS, quality=8)
    wr.send(None)
    grey = np.full((H, W, 3), 150, np.uint8)
    for _ in range(FPS * SECS):
        wr.send(np.ascontiguousarray(grey))
    wr.close()
    info = probe(clip)
    frame = np.full((info.height, info.width, 3), 150, np.uint8)

    off, on = built(False, clip, info), built(True, clip, info)
    el = [e for e in off.p.theme.elements if e.kind == "splits_list"][0] \
        if hasattr(off, "p") else None

    # A tau a hair after a split lands: that is the only moment the animation is visible, so
    # it is the moment the two settings must differ at, and the moment "off" must be clean.
    shots = [6.5 + 0.9 * k for k in range(12)]
    just_landed = (shots[8] - 5.0) + 0.04          # 40 ms after the 9th split, mid-pulse

    def redness(comp, tau):
        """How red the newest row's band is, against a row that never animates."""
        img = px(comp.compose(float(tau), [frame]))
        ih, iw = img.shape[:2]
        col = img[:, int(iw * 0.015):int(iw * 0.125)].astype(np.int16)
        # the panel's rows, top of the list downwards; row 0 is the newest
        top = col[int(ih * 0.215):int(ih * 0.275)]
        settled = col[int(ih * 0.395):int(ih * 0.455)]
        def red(a):
            return float((a[:, :, 2] - np.maximum(a[:, :, 1], a[:, :, 0])).clip(0).mean())
        return red(top), red(settled)

    off_top, off_set = redness(off, just_landed)
    on_top, on_set = redness(on, just_landed)
    print(f"animation OFF: newest row redness {off_top:.2f}, settled row {off_set:.2f}")
    print(f"animation ON : newest row redness {on_top:.2f}, settled row {on_set:.2f}")

    # With it off there must be no bar: the newest row is no redder than a settled one.
    assert off_top <= off_set + 1.5, (
        f"a red bar is sitting on the newest row with the animation off "
        f"({off_top:.2f} against {off_set:.2f} for a settled row)")

    # With it on the bar must still appear, or the fix broke the feature it was guarding.
    assert on_top > off_top + 3.0, (
        f"the landing bar no longer shows with the animation on ({on_top:.2f} vs {off_top:.2f})")
    print("off is clean, on still flashes: the two settings actually differ")

    # And with it off the panel must look the same just after a split as well between them -
    # no pulse state leaking into a mode that has no pulse.
    between = (shots[8] - 5.0) + 0.55
    a = px(off.compose(float(just_landed), [frame]))
    b = px(off.compose(float(between), [frame]))
    ih, iw = a.shape[:2]
    wa = a[int(ih * 0.20):int(ih * 0.30), int(iw * 0.015):int(iw * 0.125)]
    wb = b[int(ih * 0.20):int(ih * 0.30), int(iw * 0.015):int(iw * 0.125)]
    diff = int(np.abs(wa.astype(np.int16) - wb.astype(np.int16)).max())
    assert diff <= 6, f"the newest row changes between frames with the animation off (max {diff})"
    print(f"steady with the animation off: largest change across the pulse window {diff}/255")
