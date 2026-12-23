"""Several pictures on the title card: a sponsor row."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage
app = QGuiApplication.instance() or QGuiApplication([])
import cv2
from ipsc import intro_card
from ipsc.match import Intro, Match

root = tempfile.mkdtemp(prefix="ipsc-spon-")


def logo(name, w, h, col):
    a = np.full((h, w, 3), 255, np.uint8)
    cv2.rectangle(a, (4, 4), (w - 5, h - 5), col, -1)
    p = os.path.join(root, name)
    cv2.imwrite(p, a)
    return p


wide = logo("wide.png", 400, 100, (40, 180, 240))
square = logo("square.png", 160, 160, (90, 220, 120))
tall = logo("tall.png", 100, 200, (240, 140, 60))


def px(img):
    b = img.convertToFormat(QImage.Format_ARGB32)
    a = np.frombuffer(b.constBits(), dtype=np.uint8).reshape(b.height(), b.bytesPerLine() // 4, 4)
    return a[:, :b.width(), :].copy()


# --- no logos: nothing drawn, and nothing breaks -------------------------
plain = Intro(enabled=True, title="T", seconds=4.0)
assert intro_card.logo_row(plain, 1920, 1080) == []
base = px(intro_card.render(plain, 640, 360, 0.5))

# --- a row, laid out left to right, each keeping its own shape -----------
i = Intro(enabled=True, title="T", seconds=4.0, logos=[wide, square, tall],
          logo_h=0.12, logo_y=0.85, logo_gap=0.03)
row = intro_card.logo_row(i, 1920, 1080)
assert len(row) == 3, row
xs = [x for _q, x, _y, _w, _h in row]
assert xs == sorted(xs), "the row runs left to right, in the order given"
hs = [h for _q, _x, _y, _w, h in row]
assert max(hs) - min(hs) < 1.0, "they share a height"
ratios = {os.path.basename(q): round(w / h, 2) for q, _x, _y, w, h in row}
assert ratios["wide.png"] > 3.0 and 0.9 < ratios["square.png"] < 1.1 and ratios["tall.png"] < 0.6, \
    f"each must keep its own shape: {ratios}"
# centred as a block
left, right = row[0][1], row[-1][1] + row[-1][3]
assert abs((left + right) / 2 - 960) < 2.0, f"the row should be centred ({left:.0f}..{right:.0f})"

# --- they are actually painted -------------------------------------------
with_logos = px(intro_card.render(i, 640, 360, 0.5))
assert not np.array_equal(base[..., :3], with_logos[..., :3]), "the logos must be drawn"
band = with_logos[int(360 * 0.78):int(360 * 0.93), :, :3].astype(int)
assert band.max() > 120, "there should be colour where the row is"

# --- too many to fit are shrunk to suit, not run off the frame ----------
many = Intro(enabled=True, seconds=4.0, logos=[wide] * 9, logo_h=0.18, logo_gap=0.03)
mrow = intro_card.logo_row(many, 1920, 1080)
assert len(mrow) == 9
assert mrow[0][1] >= 0 and (mrow[-1][1] + mrow[-1][3]) <= 1920 + 1, \
    "a long row must be shrunk to fit, not spill off the sides"
assert mrow[0][4] < 0.18 * 1080, "which means shorter than asked for"

# --- a missing file is skipped, not fatal --------------------------------
gone = Intro(enabled=True, seconds=4.0, logos=[wide, os.path.join(root, "nope.png"), square])
assert len(intro_card.logo_row(gone, 1920, 1080)) == 2
assert px(intro_card.render(gone, 320, 180, 0.5)).shape[0] == 180

# --- the row animates with the card rather than popping in ---------------
early = px(intro_card.render(i, 640, 360, 0.01))
mid = px(intro_card.render(i, 640, 360, 0.5))
strip = slice(int(360 * 0.78), int(360 * 0.93))
assert int(np.abs(mid[strip, :, :3].astype(int) - base[strip, :, :3].astype(int)).sum()) > \
       int(np.abs(early[strip, :, :3].astype(int) - base[strip, :, :3].astype(int)).sum()), \
    "the row should fade in with the card"

# --- height and position actually move it --------------------------------
low = Intro(enabled=True, seconds=4.0, logos=[square], logo_y=0.30, logo_h=0.12)
assert intro_card.logo_row(low, 1920, 1080)[0][2] < intro_card.logo_row(i, 1920, 1080)[0][2]
big = Intro(enabled=True, seconds=4.0, logos=[square], logo_h=0.25)
assert intro_card.logo_row(big, 1920, 1080)[0][4] > intro_card.logo_row(i, 1920, 1080)[0][4]

# --- it survives a save and reload ---------------------------------------
m = Match(name="M")
m.intro = i
back = Match.from_json(m.to_json())
assert back.intro.logos == [wide, square, tall]
assert abs(back.intro.logo_h - 0.12) < 1e-9 and back.intro.logo_band is True
# an older match file has none, and still opens
assert Match.from_json('{"name":"old","intro":{"title":"T"}}').intro.logos == []
print("OK")
