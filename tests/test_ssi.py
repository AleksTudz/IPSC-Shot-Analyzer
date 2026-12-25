"""Shoot'n Score It import against a local stand-in server.   python tests/test_ssi.py

The stand-in follows the request shapes of SSI's GraphQL API (x-api-key + JWT, token_auth /
refresh_token mutations, event(...) and stage(content_type: 24, ...) queries). It also expires
the login token once and answers 429 once, to check the client copes.
"""
import json
import os
import sys
import tempfile
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["XDG_DATA_HOME"]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# in-memory keyring, so the keyring path is exercised too
store = {}
kr = types.ModuleType("keyring")
kr.get_keyring = lambda: "memory"
kr.get_password = lambda s, u: store.get((s, u))
kr.set_password = lambda s, u, p: store.__setitem__((s, u), p)
kr.delete_password = lambda s, u: store.pop((s, u), None)
sys.modules["keyring"] = kr

from ipsc import ssi                          # noqa: E402
from ipsc.models import Shooter               # noqa: E402

KEY, EMAIL, PWD = "test-key-123", "me@example.com", "s3cret"
log = []
state = {"expire_once": True, "busy_once": True, "jwt_n": 0}

MATCH = {"id": "26547", "name": "Swedish Handgun Open 2026", "starts": "2026-10-03T08:00:00",
         "stages": [{"id": "901", "number": 1, "name": "Barricades", "max_points": 65, "minimum_rounds": 13},
                    {"id": "902", "number": 2, "name": "Speed", "max_points": 40, "minimum_rounds": 8}],
         "competitors_approved_w_wo_results_not_dnf": [
             {"id": "5001", "first_name": "Johan", "last_name": "Andersson", "number": "17", "club": "Stockholms PK",
              "get_division_display": "Production Optics", "shoots_handgun_major": False, "category": ""},
             {"id": "5002", "first_name": "Anna", "last_name": "Berg", "number": "18", "club": "Göteborgs SK",
              "get_division_display": "Standard", "shoots_handgun_major": True, "category": "L"}]}
CARDS = {"901": [{"competitor": {"id": "5001"}, "ascore": 7, "bscore": 0, "cscore": 5, "dscore": 0, "miss": 0,
                  "penalty": 0, "procedural": 0, "points": "50.0", "hitfactor": "4.7529", "time": "10.52",
                  "disqualified": False, "stage_not_fired": False},
                 {"competitor": {"id": "5002"}, "ascore": 10, "bscore": 1, "cscore": 1, "dscore": 1, "miss": 0,
                  "penalty": 1, "procedural": 1, "points": "40.0", "hitfactor": "3.9", "time": "10.25",
                  "disqualified": False, "stage_not_fired": False}]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj, headers=()):
        body = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        q, v = d["query"], d.get("variables") or {}
        log.append((q.split("(")[0].strip(), self.headers.get("Authorization", "")))
        if self.headers.get("x-api-key") != KEY:
            return self.reply(200, {"errors": [{"message": "Invalid API key"}]})
        if "token_auth" in q:
            ok = v.get("email") == EMAIL and v.get("pwd") == PWD
            state["jwt_n"] += 1
            return self.reply(200, {"data": {"token_auth": {
                "success": ok, "errors": None if ok else {"nonFieldErrors": ["bad"]},
                "token": {"token": f"jwt{state['jwt_n']}"} if ok else None,
                "refresh_token": {"token": "rt1", "expires_at": "2027-01-01T00:00:00Z"} if ok else None}}})
        if "refresh_token(" in q:
            ok = v.get("rt") == "rt1"
            state["jwt_n"] += 1
            return self.reply(200, {"data": {"refresh_token": {
                "success": ok, "errors": None, "token": {"token": f"jwt{state['jwt_n']}"} if ok else None,
                "refresh_token": {"token": "rt1", "expires_at": "2027-01-01T00:00:00Z"} if ok else None}}})
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("JWT jwt"):
            return self.reply(200, {"errors": [{"message": "You do not have permission"}]})
        if "stage(" in q and state["expire_once"]:
            state["expire_once"] = False
            return self.reply(200, {"errors": [{"message": "Signature has expired"}], "data": None})
        if "event(" in q:
            assert v == {"ct": 22, "id": "26547"}, v
            return self.reply(200, {"data": {"event": MATCH}})
        if "stage(" in q:
            assert v["ct"] == 24, v
            if v["id"] == "902" and state["busy_once"]:
                state["busy_once"] = False
                return self.reply(429, {"errors": [{"message": "slow down"}]}, [("Retry-After", "1")])
            return self.reply(200, {"data": {"stage": {"id": v["id"], "number": 1, "name": "x",
                                                        "scorecards": CARDS.get(v["id"], [])}}})
        return self.reply(400, {"errors": [{"message": "unknown"}]})


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/graphql/"
tmp = Path(tempfile.mkdtemp())

# 1. links
assert ssi.parse_match_url("https://shootnscoreit.com/event/22/26547/") == (22, "26547")
assert ssi.parse_match_url("shootnscoreit.com/event/22/26547") == (22, "26547")
try:
    ssi.parse_match_url("https://example.com/x")
    raise AssertionError
except ssi.SSIError:
    pass

# 2. login needed, wrong password, then right one; password never stored
cr = ssi.Credentials(tmp / "ssi.json")
cr.api_key, cr.email = KEY, EMAIL
cr.save()
c = ssi.SSIClient(cr, URL)
try:
    c.match("https://shootnscoreit.com/event/22/26547/")
    raise AssertionError("should need a login")
except ssi.SSILoginNeeded:
    pass
try:
    c.login("wrong")
    raise AssertionError
except ssi.SSIError as e:
    assert "didn't accept" in str(e)
c.login(PWD)
saved = (tmp / "ssi.json").read_text()
assert PWD not in saved and KEY not in saved and "rt1" not in saved, saved     # secrets in the keyring
assert store[(ssi.Credentials.SERVICE, "api-key")] == KEY and store[(ssi.Credentials.SERVICE, EMAIL)] == "rt1"
print("login: wrong password refused; password not stored; API key + login kept in the keyring")

# 3. match + scorecards, with an expired token on the way (refreshed automatically)
m = c.match("https://shootnscoreit.com/event/22/26547/")
assert m.name.startswith("Swedish") and [s.number for s in m.stages] == [1, 2] and len(m.competitors) == 2
cards = c.scorecards("901")
j = cards["5001"]
assert (j.a, j.c, j.d, j.miss, j.no_shoot, j.procedural, j.time, j.points) == (7, 5, 0, 0, 0, 0, 10.52, 50.0)
a = cards["5002"]
assert (a.c, a.no_shoot, a.procedural) == (2, 1, 1), "bscore + cscore = C; penalty = no-shoot"
print(f"match '{m.name}': {len(m.stages)} stages, {len(m.competitors)} shooters; "
      f"Johan stage 1: {j.a}A {j.c}C, {j.time} s, {j.points} pts (after an automatic token refresh)")
n = len(log)
c.match("https://shootnscoreit.com/event/22/26547/")
c.scorecards("901")
assert len(log) == n, "results are cached – no repeat requests"

# 4. busy server: friendly error and a back-off, then it works
try:
    c.scorecards("902")
    raise AssertionError
except ssi.SSIError as e:
    assert "busy" in str(e)
try:
    c.scorecards("902")
    raise AssertionError("must wait during back-off")
except ssi.SSIError as e:
    assert "slow down" in str(e)
import time  # noqa: E402
time.sleep(1.2)
assert c.scorecards("902") == {}
print("busy (429): user told to wait, no requests during the back-off, then fine")

# 5. a new session logs in from the saved refresh token – no password
c2 = ssi.SSIClient(ssi.Credentials(tmp / "ssi.json"), URL)
assert c2.match("https://shootnscoreit.com/event/22/26547/").name
print("restart: logged in again from the kept login, no password needed")

# 6. bad API key: clear message
cr3 = ssi.Credentials(tmp / "ssi.json")
cr3.api_key = "nope"
try:
    ssi.SSIClient(cr3, URL).login(PWD)
    raise AssertionError
except ssi.SSIError as e:
    assert "API key is invalid" in str(e)
print("wrong API key: clear message")

# 7. into a stage's shooter
sh = Shooter()
ssi.apply_scorecard(sh, m.competitors[0], j)
assert (sh.first_name, sh.club, sh.discipline, sh.power_factor, sh.alpha, sh.charlie, sh.score, sh.official_time) == \
    ("Johan", "", "Production Optics", "Minor", 7, 5, 50.0, 10.52)

# 8. the Stage setup form, end to end (dialog driven like a user)
from PySide6.QtWidgets import QApplication            # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc.ui import ssi_dialog                         # noqa: E402
from ipsc.ui.setup_dialog import SetupDialog           # noqa: E402
client = ssi.SSIClient(ssi_dialog.credentials(), URL)
client.creds.api_key, client.creds.email = KEY, EMAIL
client.creds.save()
client.login(PWD)


def run_dialog(self):
    self.url.setText("https://shootnscoreit.com/event/22/26547/")
    self.fetch_match()
    t0 = time.time()
    while self.match is None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)
    assert self.comp.currentText().startswith("#17 · Johan Andersson"), "preselects the shooter named in the form"
    self.stage_cb.setCurrentIndex(0)
    self.grab().save(str(tmp / "ssi_dialog.png"))
    self.fetch_stage()
    t0 = time.time()
    while self.card is None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)
    return 1


ssi_dialog.SSIImportDialog.exec = run_dialog
orig_init = ssi_dialog.SSIImportDialog.__init__
ssi_dialog.SSIImportDialog.__init__ = lambda self, f="", l="", parent=None, client_=None: orig_init(self, f, l, parent, client)
d = SetupDialog()
d.f1.first.setText("Johan")
d.f1.last.setText("Andersson")
d.f1._fetch_ssi()
f = d.f1
assert (f.spins["alpha"].value(), f.spins["charlie"].value(), f.score.value(), f.otime.value()) == (7, 5, 50.0, 10.52)
assert not f.auto.isChecked() and f.disc.currentText() == "Production Optics" and f.club.text() == ""      # the club is theirs to type
assert d.stage.text() == "Stage 1 – Barricades" and f.ssi_note.isVisibleTo(d)
d.resize(760, 900)
d.show()
app.processEvents()
d.grab().save(str(tmp / "ssi_setup.png"))
print("Stage setup: one click fills hits, points, time, division, club, stage name")
print("screens:", tmp)
srv.shutdown()
print("OK")
