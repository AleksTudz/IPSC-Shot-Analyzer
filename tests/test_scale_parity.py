"""The preview and the export are the same picture.

Every surface - the analysis window, the overlay editor, the export preview, the match
preview and the export itself - goes through Composer.compose, but the previews compose at a
reduced scale. Anything sized in absolute pixels rather than in units of that scale would
then look right in one place and wrong in the other, which is the sort of thing nobody
notices until a finished video comes out different from what was on screen. So: the club
lettering, the club's own colours and the full club name are checked at both scales here.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import ESKILS_BLUE, Composer  # noqa: E402

V = str(Path(__file__).resolve().parent / "testdata" / "hud60.mp4")
info = probe(V)
FRAME = np.full((info.height, info.width, 3), 60, np.uint8)
PREVIEW = 0.4                      # roughly what the analysis window composes at


def px(img: QImage) -> np.ndarray:
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :3].copy()


def shot(club: str, scale: float) -> np.ndarray:
    sh = Shooter("Johan", "Andersson")
    sh.club = club
    sh.alpha, sh.charlie, sh.delta, sh.official_time = 9, 3, 1, 4.2
    pr = Project(mode="hud", stage_name="Stage 3", tracks=[Track(video_path=V, shooter=sh)])
    pr.tracks[0].beep_time = 1.0
    pr.tracks[0].set_shots([1.5 + 0.3 * k for k in range(13)])
    return px(Composer(pr, [info]).compose(2.0, [FRAME], scale=scale))


def blue(a: np.ndarray) -> int:
    """Pixels of the club's own deep sea blue."""
    want = (ESKILS_BLUE.blue(), ESKILS_BLUE.green(), ESKILS_BLUE.red())   # the buffer is BGR
    m = np.ones(a.shape[:2], bool)
    for ch, v in enumerate(want):
        m &= np.abs(a[..., ch].astype(int) - v) < 26
    return int(m.sum())


def bar(a: np.ndarray) -> np.ndarray:
    """The whole frame: the name plate rides at the top, the stats along the bottom."""
    return a


def club_ink(a: np.ndarray, base: np.ndarray) -> int:
    """How much of the bottom bar the club name accounts for.

    Measured against the same frame with no club at all, so the bar's own furniture - the
    times, the hit factor, the splits - cancels out and what is left is the plate growing to
    hold the name.
    """
    d = np.abs(bar(a).astype(int) - bar(base).astype(int)).sum(axis=2)
    return int((d > 30).sum())


# --- the club's lettering and colours survive the preview's scale ---------------------------
full, small = shot("S:t Eskils Skyttar", 1.0), shot("S:t Eskils Skyttar", PREVIEW)
bf, bs = blue(full), blue(small)
assert bf > 500, f"no club blue in the export-scale frame ({bf})"
assert bs > 100, f"the club blue is missing from the preview ({bs})"
# area scales with the square of the scale; allow a wide band for antialiasing at small sizes
ratio = bf / max(1, bs)
assert 0.4 / PREVIEW ** 2 < ratio < 2.6 / PREVIEW ** 2, \
    f"the plate is not the same plate at the two scales (blue {bf} vs {bs}, ratio {ratio:.1f})"
print(f"club colours: {bf} px at export scale, {bs} px in the preview (ratio {ratio:.1f}, "
      f"area ratio is {1 / PREVIEW ** 2:.1f})")

other = shot("Nynäshamns Pistol- och Sportskytteklubb", 1.0)
assert blue(other) == 0, "another club must not get S:t Eskils' colours"
print("club colours: only for S:t Eskils")

# --- the club name is written out in full, at both scales -----------------------------------
# Elision would cap the plate once the name got long enough, so a longer name that draws no
# more than a shorter one is the signature of a name being cut.
names = ["Eskilstuna PK", "Nynäshamns Pistolklubb", "Nynäshamns Pistol- och Sportskytteklubb"]
for scale in (1.0, PREVIEW):
    base = shot("", scale)
    got = [club_ink(shot(n, scale), base) for n in names]
    assert got[0] < got[1] < got[2], \
        f"at scale {scale} the club name stops growing: {list(zip(names, got))}"
    print(f"club name at scale {scale}: plate grows with the name ({got[0]} -> {got[1]} -> {got[2]} px)")

# --- and the two pictures are the same picture ----------------------------------------------
import cv2  # noqa: E402

ref = cv2.resize(full, (small.shape[1], small.shape[0]), interpolation=cv2.INTER_AREA)
d = float(np.abs(bar(ref).astype(int) - bar(small).astype(int)).mean())
assert d < 22, f"the preview is not the export (mean difference {d:.1f})"
print(f"preview vs export: the picture matches to {d:.1f}/255 after rescaling")
