"""Telling about a newer version, and closing an old one. GitHub is played by the test: nothing goes online."""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget  # noqa: E402

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
from ipsc import __version__, updates  # noqa: E402
from ipsc.ui import update_dialog as ui  # noqa: E402

FILES = ["IPSC-Shot-Analyzer-9-Setup.exe", "IPSC-Shot-Analyzer-9-x86_64.AppImage", "IPSC-Shot-Analyzer-arm64.dmg",
         "IPSC-Shot-Analyzer-intel.dmg", "ipsc-shot-analyzer_9_amd64.deb"]


def rel(tag, body="", files=FILES, **more):
    return {"tag_name": tag, "html_url": f"https://github.com/AleksTudz/IPSC-Shot-Analyzer/releases/tag/{tag}", "body": body,
            "draft": False, "prerelease": True, "assets": [{"name": f, "state": "uploaded"} for f in files], **more}


# --- versions and files
assert updates.version("v1.48.0-beta") == (1, 48, 0) and updates.version("1.9") == (1, 9, 0) and updates.version("beta") is None
assert updates.version("v1.10.0") > updates.version("v1.9.9") and updates.version(__version__)
for system, machine, n in (("win32", "", [0]), ("darwin", "arm64", [2]), ("darwin", "x86_64", [3]), ("linux", "", [1, 4])):
    assert [i for i, f in enumerate(FILES) if updates.fits(f, system, machine)] == n, system

# --- what the list means
R = lambda raw, here="1.50.0", s="win32", m="": updates.read(raw, here, s, m)  # noqa: E731
n = R([rel("v1.52.0-beta"), rel("v1.51.0-beta"), rel("v1.50.0-beta"), rel("v1.40.0-beta")])
assert n.latest.version == (1, 52, 0) and n.required is None and [q.version for q in n.between] == [(1, 52, 0), (1, 51, 0)]
assert R([rel("v1.50.0-beta")]).latest is None and R([]).latest is None and R({"message": "no"}).latest is None
assert R([rel("v1.60.0", draft=True)]).latest is None, "not published"
assert R([rel("v1.60.0", html_url="https://example.com/x")]).latest is None, "only ever GitHub's own page"
assert R([rel("v1.9.0"), rel("v1.51.0")]).latest.version == (1, 51, 0), "by number, not by the order"
building = [rel("v1.52.0", "MANDATORY UPDATE", files=FILES[:2]), rel("v1.51.0")]
assert R(building).required == (1, 52, 0)
assert R(building, s="darwin", m="arm64").required is None, "nobody is locked out before there is a file for them"
assert R(building, s="darwin", m="arm64").latest.version == (1, 51, 0)

# --- mandatory
for body in ("MANDATORY UPDATE", "Notes\r\n\r\n**Mandatory update**\r\n- more", "## MANDATORY UPDATE!", "> mandatory update."):
    assert R([rel("v1.51.0", body)]).required == (1, 51, 0), body
for body in ("This is not a mandatory update", "Mandatory updates are new", "", None):
    assert R([rel("v1.51.0", body)]).required is None, body
q = [rel("v1.53.0"), rel("v1.52.0", "MANDATORY UPDATE"), rel("v1.51.0")]
assert R(q).required == (1, 52, 0) and R(q).latest.version == (1, 53, 0), "the newest is what to get"
assert R(q, "1.52.0").required is None and R(q, "1.51.0").required == (1, 52, 0), "only those older than it"

# --- the changelog in between
log = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CHANGELOG.md"), encoding="utf-8").read()
part = updates.since(log, (1, 46, 0), (1, 48, 0))
assert part.startswith("## 1.48.0") and "## 1.47.0" in part and "1.46.0]" not in part and "## 1.46.0" not in part and "1.49.0" not in part
assert updates.since(log, (99, 0, 0), (99, 1, 0)) == ""

# --- the app, with somebody else playing GitHub
world = {"raw": [], "down": False, "asked": []}


def get(url, timeout):
    world["asked"].append(url)
    if world["down"]:
        raise OSError("no internet")
    if url == updates.API:
        return json.dumps(world["raw"]).encode()
    return b"# Changelog\n\n## [99.0.0] - x\n\n- Something new\n\n## [0.1.0]\n\n- Old\n"


updates._get = get

# the numbered address gone: by name, but only if that is still the same project
import urllib.error  # noqa: E402


def gone(repo):
    def ask(url, timeout):
        if url == updates.API:
            raise urllib.error.HTTPError(url, 404, "gone", {}, None)
        return json.dumps({"id": repo} if url == updates.BY_NAME else [rel("v99.0.0")]).encode()
    return ask


updates._get = gone(updates.REPO)
assert updates.look().latest.version == (99, 0, 0)
updates._get = gone(1)
try:
    updates.look()
    raise SystemExit("somebody else's project was believed")
except urllib.error.HTTPError:
    pass
updates._get = get
seen = []


def answer(what):
    """Presses something in the update window as soon as it is there."""
    def look():
        d = QApplication.activeModalWidget()
        if isinstance(d, ui.UpdateDialog):
            seen.append(d)
            what(d)
        else:
            QTimer.singleShot(10, look)
    QTimer.singleShot(0, look)


def wait(until, secs=10):
    end = time.time() + secs
    while not until() and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    assert until()


class Window(QWidget):
    refuse = 0

    def closeEvent(self, e):
        if self.refuse:
            self.refuse -= 1
            e.ignore()
        else:
            super().closeEvent(e)


w = Window()
w.show()
c = ui.Checker(w)
said = []
QMessageBox.information = lambda *a: said.append(a[2])
opened = []
ui.QDesktopServices.openUrl = lambda u: opened.append(u.toString())

assert ui.may_start() and not world["asked"], "nothing is closed: the start doesn't wait for anything"
c.start()
wait(lambda: c.ask is None)
assert not said and not seen, "the latest version: nothing is said"
c.start(asked=True)
wait(lambda: said)
assert __version__ in said.pop()

world["raw"] = [rel("v99.0.0-beta")]
read = []


def read_first(d):
    if not d.text.isVisible():
        d.show_news()
    if "Something new" in d.text.toPlainText():
        read.append(d.text.toPlainText())
        d.b_page.click()
    else:
        QTimer.singleShot(10, lambda: read_first(d))


answer(read_first)
c.start()
wait(lambda: read)
assert "Old" not in read[0] and not seen.pop().must and w.isVisible()
assert opened.pop().endswith("/releases/tag/v99.0.0-beta")
answer(lambda d: d.b_no.click())
c.start()
wait(lambda: seen and c.ask is None and not seen[-1].isVisible())
seen.clear()
c.start()
wait(lambda: c.ask is None)
assert not seen, "ignored"
world["raw"] = [rel("v99.1.0-beta")]
answer(lambda d: d.reject())
c.start()
wait(lambda: seen)
seen.clear()
assert not updates.ignored((99, 1, 0)), "closing the window isn't ignoring"

world["down"] = True
c.start()
wait(lambda: c.ask is None)
assert not said and not seen and ui.may_start(), "without internet the app starts as usual"

# mandatory: the window closes, also when the first answer to the unsaved work is no
world.update(raw=[rel("v99.2.0-beta", "MANDATORY UPDATE")], down=False)
updates.ignore((99, 2, 0))
w.refuse = 1


def quit_it(d):
    assert d.must
    d.b_page.click()
    assert d.isVisible(), "opening the page doesn't open the app"
    d.b_no.click()
    if w.refuse or w.isVisible():
        answer(quit_it) if len(seen) < 2 else None


answer(quit_it)
c.start()
wait(lambda: not w.isVisible())
assert len(seen) == 2 and len(opened) == 2
seen.clear()
assert updates.closed().required == (99, 2, 0)

# the next start: closed before anything opens, also without internet
answer(lambda d: d.b_no.click())
assert not ui.may_start() and len(seen) == 1
world["down"] = True
answer(lambda d: d.b_no.click())
assert not ui.may_start() and len(seen) == 2, "pulling the plug doesn't open it"
# taken back
world.update(raw=[rel("v99.2.0-beta")], down=False)
assert ui.may_start() and updates.closed() is None and len(seen) == 2
# and the version that was asked for isn't closed itself
updates._keep(required=__version__, page=rel("v1.0.0")["html_url"])
assert updates.closed() is None
print("OK", flush=True)
os._exit(0)
