"""Start-of-clip intros, the result-screen animation switch, and two-file side-by-side."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

app = QGuiApplication([])

import numpy as np  # noqa: E402

from ipsc import intro as fx  # noqa: E402
from ipsc.detect import detect_beep  # noqa: E402
from ipsc.export import export_video  # noqa: E402
from ipsc.media import load_audio, probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer, Style  # noqa: E402
from ipsc.theme import default_theme  # noqa: E402

d = Path(__file__).resolve().parent / "testdata"
out = d / "out"
out.mkdir(exist_ok=True)

# ---- the marker intros all draw something, and settle ----------------------------------------
sty = Style(default_theme(), {})


def render_marker(effect, prog, W=420, H=280):
    img = QImage(W, H, QImage.Format.Format_RGB888)
    img.fill(QColor(30, 34, 40))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    fx.draw_marker_intro(p, sty, QRectF(0, 0, W, H), W * 0.5, H * 0.55, H * 0.3,
                         QColor(201, 169, 110), "J. ANDERSSON", "GBG PK", effect, prog)
    p.end()
    b = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return b[:, :W * 3].reshape(H, W, 3).astype(np.int16)


blank = render_marker("none", 0.5)
for key in fx.MARKER_KEYS:
    if key == "none":
        assert np.abs(render_marker(key, 0.5) - blank).sum() == 0
        continue
    mid = render_marker(key, 0.5)
    late = render_marker(key, 0.95)
    drawn = int((np.abs(mid - blank).sum(2) > 0).sum())          # thin lines: count pixels, not mean
    moved = int((np.abs(late - mid).sum(2) > 0).sum())
    assert drawn > 150, f"{key}: draws almost nothing halfway through ({drawn} px)"
    assert moved > 150, f"{key}: barely changes as it plays ({moved} px)"
    assert np.abs(render_marker(key, 0.5) - mid).sum() == 0, f"{key}: not the same twice"
print(f"marker intros: {len(fx.MARKER_KEYS) - 1} effects, each draws, moves, and repeats exactly")

# out of range draws nothing at all
assert np.abs(render_marker("lock", 1.5) - blank).sum() == 0
assert np.abs(render_marker("lock", -0.2) - blank).sum() == 0

# ---- HUD passes -----------------------------------------------------------------------------
rect, region = QRectF(60, 20, 300, 60), QRectF(0, 0, 1920, 1080)
for key in fx.HUD_KEYS:
    assert fx.hud_passes(key, 0.0, rect, region) == [] or key == "none"
    done = fx.hud_passes(key, 1.0, rect, region)
    assert len(done) == 1 and done[0].alpha == 1.0 and done[0].clip is None, f"{key}: not settled"
    mid = fx.hud_passes(key, 0.5, rect, region)
    assert mid, f"{key}: nothing drawn halfway"
    if key not in ("none",):
        moved = any(ps.transform is not None or ps.clip is not None or ps.alpha < 1.0 for ps in mid)
        assert moved, f"{key}: halfway looks the same as settled"
assert len(fx.hud_passes("glitch", 0.3, rect, region)) == 3, "glitch draws its colour fringes"
assert fx.cursor_rect("typewriter", 0.5, rect) is not None
assert fx.cursor_rect("slide", 0.5, rect) is None
print(f"HUD intros: {len(fx.HUD_KEYS) - 1} effects, each arrives and settles cleanly")

s0 = fx.stagger(0.1, 0, 3)
s2 = fx.stagger(0.1, 2, 3)
assert s0 > s2, "elements must arrive one after another"
assert fx.stagger(1.0, 2, 3) == 1.0

# ---- the result screen animation switch -------------------------------------------------------
info = probe(str(d / "hud60.mp4"))
sh = Shooter("Johan", "Andersson")
sh.alpha, sh.charlie, sh.official_time = 9, 3, 4.2
pr = Project(mode="hud", tracks=[Track(video_path=str(d / "hud60.mp4"), shooter=sh)])
pr.tracks[0].beep_time = 1.0
pr.tracks[0].set_shots([1.5 + 0.3 * k for k in range(12)])
pr.export.end_in, pr.export.end_hold = "explode", 2.0
c = Composer(pr, [info])
_, ea, _ = c.tau_range()
bg = np.full((info.height, info.width, 3), 30, np.uint8)


def end_frame(project, tau):
    comp = Composer(project, [info])
    img = comp.compose(tau, [bg], scale=0.35)
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    b = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
    return b[:, :img.width() * 3].reshape(img.height(), img.width(), 3).astype(np.int16)


early_on = end_frame(pr, ea + 0.15)
pr.export.end_animate = False
early_off = end_frame(pr, ea + 0.15)
late_off = end_frame(pr, ea + 1.8)
assert np.abs(early_on - early_off).mean() > 1.0, "turning animation off changed nothing"
assert np.abs(early_off - late_off).mean() < 0.4, "with animation off the screen should just sit there"
print("result screen: the animation switch really turns the effects and the holes off")

# ---- side by side from two separate files ------------------------------------------------------
A, B = str(d / "hud60.mp4"), str(d / "hud30.mp4")
ia, ib = probe(A), probe(B)
ba = detect_beep(load_audio(A)).time
bb = detect_beep(load_audio(B)).time
assert abs(ia.fps - ib.fps) > 10, "the two files should differ, to prove they need no matching"
pr2 = Project(mode="sbs", tracks=[Track(video_path=A, shooter=Shooter("Anna", "Berg")),
                                  Track(video_path=B, shooter=Shooter("Erik", "Lind"))])
pr2.tracks[0].beep_time, pr2.tracks[1].beep_time = ba, bb
pr2.tracks[0].set_shots([ba + 0.5 + 0.3 * k for k in range(8)])
pr2.tracks[1].set_shots([bb + 0.6 + 0.35 * k for k in range(8)])
comp = Composer(pr2, [ia, ib])
for tau in (-0.4, 0.0, 0.5, 1.7):
    off_a = comp.src_time(0, tau) - ba
    off_b = comp.src_time(1, tau) - bb
    assert abs(off_a - tau) < 1e-6 and abs(off_b - tau) < 1e-6, (tau, off_a, off_b)
lo, _ = comp.limits()
assert abs(lo + min(ba, bb)) < 1e-6, "the lead-in must be cut to whichever video has the shorter run-up"
pr2.export.max_height, pr2.export.crf, pr2.export.end_hold = 360, 28, 0.6
f = str(out / "sbs_two_files.mp4")
export_video(pr2, f)
po = probe(f)
assert po.duration > 1.0 and po.width > po.height
print(f"side by side: two separate files ({ia.fps:g} fps and {ib.fps:g} fps) exported as "
      f"{po.width}x{po.height}, beeps aligned at every frame")
print("OK")
