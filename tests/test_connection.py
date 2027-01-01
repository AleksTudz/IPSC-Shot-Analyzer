"""Help > Check the connection.   python tests/test_connection.py"""
import os
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import blocked as B, connection as C, ssi_public as P      # noqa: E402

asked, MODE = [], {"v": "normal"}
TABLE = ("<table><tr><th>TIME</th><th>First name</th><th>Last name</th><th>PTS</th></tr>"
         "<tr><td>10.5</td><td>Åsa</td><td>Öberg</td><td>60</td></tr><tr><td>12</td><td>Bo</td><td>Ek</td><td>55</td></tr></table>")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        asked.append(self.path)
        body, code = "", 200
        if MODE["v"] == "portal":
            body = "<html><h1>Welcome to the hotel</h1><a href='/login'>Sign in</a></html>"
        elif MODE["v"] == "busy":
            code = 503
        elif "/match/1/" in self.path:
            code = 403
        elif "/selection/" in self.path:
            body = ("<h1>Winter &amp; <b>match</b></h1><a href='/event/stage/24/7/'>1. First</a>"
                    "<a href='/ipsc/results/stage/7/div/hg1/'>Open</a><a href='/ipsc/results/stage/7/combined/'>Combined</a>")
        else:
            body = TABLE
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"


def never(*a):
    raise AssertionError("no need to ask anybody else")


def run(url="", online=never, base=BASE, look=never):
    asked.clear()
    a = C.check(url, P.PublicClient(base), online, look if look is never else lambda u: look)
    return a, [s.ok for s in a.steps]


a, ok = run()
assert a.ok and ok == [True] * 4 and "1 stages" in a.steps[3].say and "2 results" in a.steps[3].say, a
assert len(asked) == 2 and not any("/event/" in p for p in asked), asked
a, ok = run("https://shootnscoreit.com/event/22/5/")
assert a.ok and "/match/5/" in asked[0] and len(asked) == 2
a, ok = run("https://shootnscoreit.com/event/22/1/")
assert a.ok and ok == [True] * 4 + [False] and "public" in a.steps[4].say, a
try:
    run("https://example.com/")
    raise AssertionError
except P.SSIError:
    assert not asked
for mode in ("portal", "busy"):                     # something answers, but not with a match
    MODE["v"] = mode
    for url in ("", "https://shootnscoreit.com/event/22/5/"):
        a, ok = run(url)
        assert not a.ok and ok == [True, True, True, False], (mode, a)
MODE["v"] = "normal"
print("a match is read for real; a sign-in page or a busy site isn't taken for a working connection")

s = socket.socket()
s.bind(("127.0.0.1", 0))
closed = f"http://127.0.0.1:{s.getsockname()[1]}"
s.close()
gone = lambda: urllib.error.URLError(socket.gaierror(-2, "x"))      # noqa: E731
a, ok = run(base=closed, online=lambda: None, look=B.Look())
assert not a.ok and ok == [True, None, False, None] and "blocks the app" in a.say and "refused" in a.steps[2].say, a
a, ok = run("https://shootnscoreit.com/event/22/5/", base=closed, online=gone, look=B.Look(others=False))
assert not a.ok and ok == [False, None, False, None] and "address" in a.steps[0].say and "either" in a.steps[1].say, a
assert "date" in C._why(urllib.error.URLError(ssl.SSLCertVerificationError("x"))) and "in time" in C._why(TimeoutError())
print("no internet, a blocked site and an untrusted connection are told apart")

# only this app is stopped
for online in (gone, lambda: None):
    a, ok = run(base=closed, online=online, look=B.Look(others=True))
    assert not a.ok and ok == [True, False, None, None] and "Another program" in a.steps[1].say and B.program() in a.steps[1].say, a
a, ok = run(base=closed, online=gone, look=B.Look(rule="No games", others=False))
assert ok == [None, False, None, None] and "No games" in a.steps[1].say, a
a, ok = run(base=closed, online=gone, look=B.Look(only_allowed=True, others=True))
assert "only lets out" in a.steps[1].say
a, ok = run(base=closed, online=gone, look=B.Look(script=True, others=False))
assert ok[1] is None and "proxy script" in a.steps[1].say
EXE = os.path.join(os.sep, "apps", "shot.exe")
RULE = f"v2.31|Action=Block|Active=TRUE|Dir=Out|Protocol=6|App={EXE}|Name=Mine|"
os.environ["APPS"] = os.path.join(os.sep, "apps")
assert B.blocking([RULE], EXE) == "Mine" and B.blocking([RULE.replace("Name=Mine", "Name=@x.dll,-1")], EXE) == ""
assert B.blocking([RULE.replace("Protocol=6|", "")], EXE) == "Mine" and B.blocking([RULE + "RPort=80|RPort=443|"], EXE) == "Mine"
for change in (("Block", "Allow"), ("TRUE", "FALSE"), ("Dir=Out", "Dir=In"), ("shot", "other"), ("Protocol=6", "Protocol=17"),
               ("Name=Mine", "RPort=80")):
    assert B.blocking([RULE.replace(*change)], EXE) is None, change
assert B.others(BASE) in (True, None) and B.others(closed) in (False, None)
print("a firewall against this very app is told apart from no internet")

from PySide6.QtWidgets import QApplication, QLabel    # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc.ui.connection_dialog import ConnectionDialog  # noqa: E402
from ipsc.ui.main_window import MainWindow              # noqa: E402


def wait(d):
    end = time.time() + 20
    while d.ask is not None and time.time() < end:
        app.processEvents()
        time.sleep(.01)
    app.processEvents()
    assert d.ask is None and d.b_check.isEnabled()


here = lambda url: C.check(url, P.PublicClient(BASE), never)    # noqa: E731
d = ConnectionDialog(check=here)
assert not d.b_check.isEnabled()
wait(d)
assert d.answer.ok and d.grid.count() == 12 and "can get match details" in d.head.text()
d.url.setText("nonsense")
d.start()
wait(d)
assert d.grid.count() == 0 and "match link" in d.head.text()
d.url.setText("https://shootnscoreit.com/event/22/1/")
d.start()
wait(d)
assert d.grid.count() == 15
if len(sys.argv) > 1:
    d.show()
    app.processEvents()
    d.grab().save(sys.argv[1])
    d.check = lambda url: C.check("", P.PublicClient(closed), gone, lambda u: B.Look(others=True))
    d.start()
    wait(d)
    d.adjustSize()
    d.grab().save(sys.argv[1].replace(".png", "2.png"))
    d.check = here
d.start()
d.reject()                                              # closed while it is asking
w = MainWindow()
assert any("connection" in x.text().lower() for m in w.menuBar().actions() for x in m.menu().actions())
print("the window in Help")
os._exit(0)
