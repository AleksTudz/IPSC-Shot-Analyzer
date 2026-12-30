"""The loading screen: up before anything heavy, follows the loading, and never in the way."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
tmp = Path(tempfile.mkdtemp())
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = str(tmp)
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
HEAVY = ("numpy", "scipy", "cv2", "ipsc.learn", "ipsc.ui.main_window")

import app as start  # noqa: E402
from PySide6.QtGui import QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

qt = QApplication([])
seen = []
from ipsc.ui import loading  # noqa: E402

paint = loading.LoadingScreen.paintEvent


def watch(self, e):
    paint(self, e)
    seen.append((self.done, [m for m in HEAVY if m in sys.modules]))


loading.LoadingScreen.paintEvent = watch
s = start.loading_screen()
assert s and s.isVisible() and s.painted
from ipsc import applog, i18n, settings, updates  # noqa: E402,F401
from ipsc.ui import update_dialog  # noqa: E402

settings.get()
assert seen[0] == (0.0, []), f"loaded before it shows: {seen[0]}"
assert not [m for m in HEAVY if m in sys.modules], "settings, log, language and the update check are light"
s.load()
s.reached(1.0)
went = [d for d, _ in seen]
assert went == sorted(went) and len(set(went)) == len(loading.STEPS) + 2 and went[-1] == 1.0, went
assert all(m in sys.modules for m in HEAVY)
first = {m: next(d for d, got in seen if m in got) for m in HEAVY}
assert first["numpy"] < first["scipy"] < first["ipsc.learn"] < first["ipsc.ui.main_window"] < 1, first
print("follows the loading", first)

plain = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(root)!r}); import ipsc.ui.main_window; "
                        "print(*sys.modules)"], capture_output=True, text=True, timeout=120).stdout.split()
extra = [n for n, _ in loading.STEPS if n not in plain]
assert not extra, f"loaded for the sake of the wave only: {extra}"

# --- the drawing
assert "<rect" not in loading.target_svg((root / "assets/icon.svg").read_text())
assert loading.target_svg((root / "assets/icon.svg").read_text()).count("stroke=") == 3, "only the rims of the holes"
one, two = s._still(1.0), s._still(2.0)
assert two.width() == 2 * one.width(), "drawn at the screen's own sharpness, not blown up"


def grab(done, lang="en", scale=1):
    i18n._app, s.done = lang, done
    s.still = s._still(float(scale))
    pm = QPixmap(s.width() * scale, s.height() * scale)
    pm.setDevicePixelRatio(scale)
    ratio = s.devicePixelRatioF
    s.devicePixelRatioF = lambda: float(scale)
    s.render(pm)
    s.devicePixelRatioF = ratio
    return pm.toImage()


def green(img, x):
    c = img.pixelColor(x, int(loading.Y * s.height() / loading.H))
    return c.green() > c.red() + 20 and c.green() > c.blue() + 20


def count(img):
    return sum(green(img, x) for x in range(int(.29 * s.width()), s.width()))


full = [count(grab(d)) for d in (0.0, 0.3, 0.7, 1.0)]
assert full == sorted(full) and full[0] <= 4 and full[3] > 2 * full[1], full
words = {c: i18n.look_up("Loading…", c) for c in i18n.LANGUAGES}
assert len(set(words.values())) == 6, words
from PySide6.QtGui import QFont, QFontMetricsF  # noqa: E402

f = QFont("Barlow Condensed")
f.setPixelSize(24)
assert all(206 + QFontMetricsF(f).horizontalAdvance(w) < 560 for w in words.values()), "clear of the version number"
pictures = {c: grab(.5, c) for c in i18n.LANGUAGES}
assert all(pictures[c] != pictures["en"] for c in words if c != "en")
i18n._app = "en"
if len(sys.argv) > 1:
    for c in words:
        grab(.55, c, 3).save(f"{sys.argv[1]}/load_{c}.png")
    i18n._app = "en"
s.finish()
assert not s.isVisible() and qt is QApplication.instance()
print("the drawing", list(words.values()))

# --- out of the way of the message that a version is closed
order = []


class Told:
    def __init__(self, news):
        order.append("told")

    def exec(self):
        order.append("read")


class News:
    required = object()


update_dialog.updates = type("U", (), dict(closed=staticmethod(lambda: News()), look=staticmethod(lambda: None), TIMEOUT=1))
update_dialog.UpdateDialog = Told
assert update_dialog.may_start(lambda: order.append("hidden")) is False and order[0] == "hidden", order
update_dialog.updates.closed = staticmethod(lambda: None)
assert update_dialog.may_start(lambda: order.append("no")) is True and "no" not in order
print("a closed version")

# --- the app starts without it too
start.asset = lambda *n: str(tmp / "gone.svg")
applog.setup(False)
assert start.loading_screen() is None
assert "loading screen" in applog.log_path().read_text(encoding="utf-8")
print("without it")

# --- and the whole of main(), as the user starts it
code = f'''
import sys, json; sys.path.insert(0, {str(root)!r}); sys.argv = ["app.py"]
import app
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from ipsc.ui import loading
from ipsc import updates
def offline(*a, **k): raise OSError("no net in tests")
updates.look = offline
marks = []
p = loading.LoadingScreen.paintEvent
loading.LoadingScreen.paintEvent = lambda self, e: (p(self, e), marks.append(self.done))[0]
real = QApplication.exec
def go(*a):
    def look():
        up = [type(w).__name__ for w in QApplication.topLevelWidgets() if w.isVisible()]
        print("RESULT" + json.dumps([marks, up]), flush=True)
        QApplication.exit(0)
    QTimer.singleShot(300, look)
    return real()
app.QApplication.exec = go
app.main()
'''
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180)
line = [x for x in r.stdout.splitlines() if x.startswith("RESULT")]
assert r.returncode == 0 and line, r.stdout[-500:] + r.stderr[-2000:]
marks, up = json.loads(line[0][6:])
assert marks[0] == 0 and marks[-1] == 1 and up == ["MainWindow"], (marks, up)
print("the real start:", len(marks), "steps, then", up)
os._exit(0)
