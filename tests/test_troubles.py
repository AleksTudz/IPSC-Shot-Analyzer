"""What goes wrong is in the log: the major things always, everything else in verbose.   python tests/test_troubles.py"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HOME = tempfile.mkdtemp()
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = HOME
ROOT = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, ROOT)


def child(code):
    """The app in a process of its own, since it is to crash."""
    return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {ROOT!r})\nfrom ipsc import applog\n"
                           "applog.setup(False); applog.watch()\n" + code], capture_output=True, text=True, timeout=120)


from ipsc import applog                                 # noqa: E402

log = lambda: applog.log_path().read_text(encoding="utf8") if applog.log_path().exists() else ""     # noqa: E731
child("pass")
assert "started version=" in log() and "closed" in log() and "properly" not in log(), log()
child("import ctypes\ndef while_exporting():\n    ctypes.string_at(0)\nwhile_exporting()")
child("pass")
assert "wasn't closed properly the last time" in log() and "while_exporting" in log(), log()[-1500:]
n = log().count("properly")
first = subprocess.Popen([sys.executable, "-c", f"import sys, time; sys.path.insert(0, {ROOT!r})\nfrom ipsc import applog\n"
                          "applog.setup(False); applog.watch(); print('up', flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
first.stdout.readline()
child("pass")
assert log().count("properly") == n, "open twice is no crash"
first.kill()
child("pass")                                           # killed, and not even cleared away by the system yet
assert log().count("properly") == n + 1, log()[-800:]
first.wait()
n += 1
child("pass")
assert log().count("properly") == n, "said once"
child("import threading\ndef job():\n    raise ValueError('lost in a thread')\nt = threading.Thread(target=job); t.start(); t.join()")
assert "unhandled ValueError in thread" in log() and "lost in a thread" in log()
child("raise KeyError('at the top')")
assert "unhandled KeyError" in log()
print("a crash in a library, an error in a thread and one at the top are all found afterwards")

# ------------------------------------------------------------------ major always, the rest in verbose
applog.setup(False)


def tried(major=False):
    try:
        raise OSError("disk full")
    except OSError:
        applog.quiet("a small thing" if not major else "the settings couldn't be saved", major=major)


def new(fn):
    """What fn puts in the log."""
    was = len(log())
    fn()
    return log()[was:]


assert new(tried) == "", "a small error that was worked around isn't major"
assert "the settings couldn't be saved: OSError: disk full (test_troubles.py:" in new(lambda: tried(True))
applog.setup(True)
got = new(tried)
assert "a small thing: OSError: disk full" in got and "Traceback" in got
assert new(lambda: [tried() for _ in range(300)]).count("a small thing:") == 4, "the 2nd, 3rd, 10th and 100th"
applog.setup(False)
home = os.path.expanduser("~")
assert home not in new(lambda: applog.error("no film at %s", os.path.join(home, "film.mp4"))) and "~" in log().splitlines()[-1]
assert "no film at ~" in applog.recent()
print("major things always, small ones in verbose, and nothing thirty times a second")

# ------------------------------------------------------------------ the windows
from PySide6.QtCore import qWarning                     # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402
app = QApplication([])
for k in ("critical", "warning", "information"):
    setattr(QMessageBox, k, staticmethod(lambda *a, **q: QMessageBox.Ok))
applog.STILL = 1.5
applog.watch_window(app)
got = new(lambda: QMessageBox.critical(None, "Error", "<b>Out of</b> space"))
assert "ERROR" in got and "shown to the user (test_troubles.py:" in got and "Error | Out of space" in got, got
assert new(lambda: QMessageBox.information(None, "Done", "Saved")) == "" and new(lambda: qWarning("a font")) == ""
applog.setup(True)
assert "Done | Saved" in new(lambda: QMessageBox.information(None, "Done", "Saved")) and "Qt: a font" in new(lambda: qWarning("a font"))
applog.setup(False)


def spin(s):
    end = time.time() + s
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def busy_with_a_film():
    time.sleep(4.5)


spin(1.5)
busy_with_a_film()
spin(2.5)
assert "hasn't answered" in log() and "busy_with_a_film" in log() and "answers again" in log(), log()[-800:]

from ipsc.ui.main_window import Worker                  # noqa: E402


def job(fn, cancel=False):
    w = Worker(fn)
    w.cancelled = cancel
    w.start()
    w.wait(5000)
    spin(0.1)


assert "a job failed after" in new(lambda: job(lambda p, c: 1 / 0)) and "ZeroDivisionError" in log()
assert new(lambda: job(lambda p, c: 1 / 0, True)) == "", "cancelled isn't failed"
print("message boxes, a window that stands still and a job that fails")

# ------------------------------------------------------------------ fetching
import socket                                           # noqa: E402
from http.server import BaseHTTPRequestHandler, HTTPServer  # noqa: E402
from ipsc import ssi_public                             # noqa: E402

PAGE = {"v": (403, "")}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(PAGE["v"][0])
        self.end_headers()
        self.wfile.write(PAGE["v"][1].encode())


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
s = socket.socket()
s.bind(("127.0.0.1", 0))
closed = s.getsockname()[1]
s.close()


def fetch(port):
    try:
        ssi_public.PublicClient(f"http://127.0.0.1:{port}").match("https://shootnscoreit.com/event/22/5/")
    except ssi_public.SSIError:
        pass


got = new(lambda: fetch(closed))
assert "couldn't fetch http" in got and "/match/5/" in got and "ConnectionRefusedError" in got, got
assert "HTTP Error 403" in new(lambda: fetch(srv.server_port))
PAGE["v"] = (200, "<h1>Hotel guests</h1>")
assert "no stages found" in new(lambda: fetch(srv.server_port)) and "Hotel guests" in log()
try:
    ssi_public.parse_stage_table("<table><tr><th>TIME</th><th>Namn</th></tr><tr><td>1</td><td>Åsa Ek</td></tr></table>")
except ssi_public.SSIError:
    pass
assert "no results table was recognised" in log() and "Åsa" not in log(), "what the page looked like, and not who was on it"
print("a fetch that fails says which address and what happened")
os._exit(0)
