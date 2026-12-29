"""Public Shoot'n Score It results (no account).   python tests/test_ssi_public.py
Stand-in pages built like SSI's public results pages: a selection page listing stages
('1. IPSC') with division links and 'Combined', and stage tables whose headers carry <br>."""
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = tempfile.mkdtemp()
os.environ["APPDATA"] = os.environ["XDG_DATA_HOME"]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ipsc import ssi_public as P              # noqa: E402
from ipsc.ssi_public import SSIError          # noqa: E402

assert P.parse_match_url("https://shootnscoreit.com/event/22/26547/") == P.parse_match_url("shootnscoreit.com/event/22/26547") == (22, "26547")
try:
    P.parse_match_url("https://example.com/x")
    raise AssertionError
except SSIError:
    pass

HEAD = ['', 'STAGE<br>%', 'STAGE<br>PTS', 'HIT<br>FACTOR', 'PTS', 'TIME', 'First name', 'Last name', 'DIV', 'CAT', 'Club']
ROWS = {
    "94872": [["1", "100.00", "115.0000", "4.0963", "97", "23.68", "Ricardo", "Soler", "Production-", "- (None)", "-"],
              ["2", "93.47", "107.4866", "3.8287", "101", "26.38", "Robert", "Becker", "Production-", "- (None)", "VDS"],
              ["3", "88.50", "101.7766", "3.6253", "101", "27.86", "Vinko", "Rosic", "Production-", "S (Senior)", "Stockholm"],
              ["4", "80.00", "92.0000", "3.2000", "80", "25.00", "Åsa", "Öberg", "Open+", "L (Lady)", "Göteborgs SK"]],
    "94994": [["1", "100.00", "60.0000", "5.7034", "60", "10.52", "Åsa", "Öberg", "Open+", "L (Lady)", "Göteborgs SK"],
              ["2", "70.00", "42.0000", "4.0000", "54", "13.50", "Ricardo", "Soler", "Production-", "- (None)", "-"]],
}
COMBINED = True
log = []


def table(sid):
    th = "".join(f"<th>{h}</th>" for h in HEAD)
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in ROWS[sid])
    return (f"<html><head><title>SSI stage results</title></head><body><h2>1. IPSC stage results</h2>"
            f"<table class='table'><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"
            f"<h3>Disqualified</h3><p>457. Jesper Martinsson</p></body></html>")


def selection():
    out = ["<html><head><title>SSI match results</title></head><body><h1>Punishment Forest challenge</h1>",
           "<p>Stage results</p>"]
    for sid, label in (("94872", "1. IPSC"), ("94994", "2. Gropen")):
        out.append(f'<div><a href="/event/stage/24/{sid}/">{label}</a></div><div>')
        for code, name in (("hg1", "Open"), ("hg3", "Production")):
            out.append(f'<a href="/ipsc/results/stage/{sid}/div/{code}/">{name}</a> ')
            out.append(f'<a href="/ipsc/results/stage/{sid}/div/{code}/cat/S/">{name} Senior</a> ')
        if COMBINED:
            out.append(f'<a href="/ipsc/results/stage/{sid}/combined/">Combined</a>')
        out.append("</div>")
    return "".join(out) + "</body></html>"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        log.append(self.path)
        p = self.path
        if p == "/ipsc/results/match/27524/selection/":
            body = selection()
        elif "/ipsc/results/stage/" in p and "/cat/" not in p:
            sid = p.split("/")[4]
            if "/div/" in p:          # per-division page: only that division's rows
                want = {"hg1": "Open", "hg3": "Production"}[p.split("/")[6]]
                keep = [r for r in ROWS[sid] if r[8].rstrip("+-") == want]
                saved = ROWS[sid]
                ROWS[sid] = keep
                body = table(sid)
                ROWS[sid] = saved
            else:
                body = table(sid)
        else:
            self.send_response(404)
            self.end_headers()
            return
        b = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"
URL = "https://shootnscoreit.com/event/22/27524/"

c = P.PublicClient(BASE)
m = c.match(URL)
assert m.name == "Punishment Forest challenge" and [(s.number, s.name) for s in m.stages] == [(1, "IPSC"), (2, "Gropen")]
assert m.stages[0].combined_url.endswith("/94872/combined/") and len(m.stages[0].result_urls) == 2, m.stages[0]
rows = c.stage_rows(m.stages[0])
r = P.PublicClient.find(rows, "Ricardo", "Soler")
assert (r.points, r.time, r.hit_factor, r.division, r.power_factor, r.club) == (97.0, 23.68, 4.0963, "Production", "Minor", "")
a = P.PublicClient.find(rows, "asa", "OBERG")
assert (a.division, a.power_factor, a.category, a.club) == ("Open", "Major", "L (Lady)", "Göteborgs SK")
assert P.PublicClient.find(rows, "Jesper", "Martinsson") is None, "DQ'd shooters aren't in the table"
print(f"match '{m.name}', stages {[s.number for s in m.stages]}; Soler stage 1: {r.points:g} pts, {r.time} s, "
      f"HF {r.hit_factor}, {r.division} {r.power_factor}; accents/case ignored in names")
n = len(log)
c.stage_rows(m.stages[0])
assert len(log) == n, "each page is read once"

# no 'Combined' page: falls back to the division pages
COMBINED = False
c2 = P.PublicClient(BASE)
m2 = c2.match(URL)
assert not m2.stages[1].combined_url
rows2 = c2.stage_rows(m2.stages[1])
assert {(x.first_name, x.time) for x in rows2} == {("Åsa", 10.52), ("Ricardo", 13.5)}
print("without a 'Combined' page: read the division pages instead")
COMBINED = True

# not a results page / unknown match
try:
    P.PublicClient(BASE).match("https://shootnscoreit.com/event/22/99999/")
    raise AssertionError
except SSIError as e:
    assert "no public results" in str(e).lower()

# Stage setup, public mode, driven like a user
from PySide6.QtWidgets import QApplication            # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc.ui import ssi_dialog                         # noqa: E402
from ipsc.ui.setup_dialog import SetupDialog           # noqa: E402
shots = {}


def run_dialog(self):
    self.url.setText(URL)
    self.fetch_match()
    t0 = time.time()
    while self.match is None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)
    assert self.comp.currentText().startswith("Åsa Öberg"), self.comp.currentText()
    self.stage_cb.setCurrentIndex(1)
    self.show()
    app.processEvents()
    shots["dlg"] = self.grab()
    self.fetch_stage()
    t0 = time.time()
    while self.public_row is None and time.time() - t0 < 10:
        app.processEvents()
        time.sleep(0.02)
    return 1


ssi_dialog.SSIImportDialog.exec = run_dialog
orig = ssi_dialog.SSIImportDialog.__init__
ssi_dialog.SSIImportDialog.__init__ = lambda self, f="", l="", parent=None: orig(self, f, l, parent,
                                                                                  public=P.PublicClient(BASE))
d = SetupDialog()
d.f1.first.setText("Åsa")
d.f1.last.setText("Öberg")
d.f1.spins["alpha"].setValue(9)               # hits typed by the user stay untouched
d.f1.club.setText("S:t Eskils Skyttar")       # and so does the club, which SSI cuts off mid-word
d.f1._fetch_ssi()
f = d.f1
assert (f.score.value(), f.otime.value(), f.disc.currentText(), f.pf.currentText()) == \
    (60.0, 10.52, "Open", "Major")
assert f.club.text() == "S:t Eskils Skyttar", f.club.text()
assert f.spins["alpha"].value() == 9 and not f.auto.isChecked()
# The stage's number is its own field now, so that it can be its own object on the overlay;
# the name field holds just the name rather than "Stage 2 – Gropen".
assert d.stage_no.text() == "2" and d.stage.text() == "Gropen", (d.stage_no.text(), d.stage.text())
assert d.match_name.text() == "Punishment Forest challenge", d.match_name.text()
# and the placings came back with the row
sh2 = d.f1.track.shooter
d.f1.apply()
assert sh2.stage_place >= 1 and sh2.combined_place >= 1, \
    f"a fetched stage should know where they came ({sh2.stage_place}, {sh2.combined_place})"
assert ssi_dialog.Last().url == URL and list(ssi_dialog.Last().picked.values()) == [["Åsa", "Öberg"]], "remembered for next time"
out = Path(tempfile.mkdtemp())
shots["dlg"].save(str(out / "public_dialog.png"))
print(f"Stage setup (public): time 10.52 s, 60 pts, Open Major, club, match + stage 2 'Gropen', "
      f"placed {sh2.stage_place} in division / {sh2.combined_place} combined; typed hits kept")
print("screens:", out)
srv.shutdown()
print("OK")

# --- the match's name, out of a page title written for a browser tab -------------------------
from ipsc.ssi_public import _match_title  # noqa: E402

for raw, want in (("SSI results for Smedjans Xmas - 3", "Smedjans Xmas"),
                  ("Resultat för Smedjans X-mas – 12", "Smedjans X-mas"),
                  ("Smedjans Xmas 2026", "Smedjans Xmas 2026"),
                  ("results for", "results for")):          # nothing left: keep the original
    got = _match_title(raw)
    assert got == want, f"{raw!r} -> {got!r}, wanted {want!r}"
print("match name: the boilerplate and the stage number come off the page title")

# --- the club is never taken from SSI at all --------------------------------------------------
# The results cell cuts it off mid-word ("S:t Eskil…"), and the field in the stage setup is
# typed by the person whose club it is. That field wins.
from ipsc.models import Shooter as _Sh  # noqa: E402
from ipsc.ssi_public import PublicRow as _PR, apply_row  # noqa: E402

_sh = _Sh("Aleks", "Tudzarovski")
_sh.club = "S:t Eskils Skyttar"
apply_row(_sh, _PR(first_name="Aleks", last_name="Tudzarovski", division="Optics",
                   club="S:t Eskil\u2026", points=90, time=11.51))
assert _sh.club == "S:t Eskils Skyttar", _sh.club
assert _sh.discipline == "Optics" and _sh.official_time == 11.51
print("club: a fetch never writes over what was typed in the stage")

# --- divisions are whole names, never prefixes -----------------------------------------------
from ipsc.ssi_public import PublicRow, _division_from_label, placings  # noqa: E402

for raw, want in (("Optics", "Optics"), ("Production Optics", "Production Optics"),
                  ("Open results", "Open"), ("Results - Standard", "Standard"),
                  ("Stage 3 Open", "Open")):
    got = _division_from_label(raw)
    assert got == want, f"{raw!r} -> {got!r}, wanted {want!r}"


def _r(first, div, hf):
    return PublicRow(first_name=first, last_name="X", division=div, hit_factor=hf)


me = _r("Me", "Optics", 6.0)
field_ = [me, _r("A", "Production Optics", 9.0), _r("B", "Production Optics", 7.0), _r("C", "Optics", 5.0)]
assert placings(field_, me) == (1, 2, 3, 4), placings(field_, me)
print("placings: a stage win in Optics is not second behind Production Optics")

# A row with no division at all must not borrow the overall ranking and call it a division
# placing - that reads as a real result and is wrong by however many divisions shot the stage.
blank = _r("Me", "", 6.0)
assert placings([blank, _r("A", "", 9.0)], blank) == (0, 0, 2, 2)
print("placings: no division means no division placing, not the whole field")

# --- the real shape of a division page --------------------------------------------------------
# Columns as Shoot'n Score It renders them, division carrying its power-factor marker and the
# club cut off mid-word by the cell.
_HTML = """<html><head><title>SSI stage results</title></head><body>
<h1>1. Nightmare Before Christmas stage results</h1>
<table>
<tr><th></th><th>STAGE %</th><th>HIT FACTOR</th><th>PTS</th><th>TIME</th>
    <th>First name</th><th>Last name</th><th>DIV</th><th>CAT</th><th>Club</th></tr>
<tr><td>1</td><td>100.00</td><td>7.8193</td><td>90</td><td>11.51</td>
    <td>Aleks</td><td>Tudzarovski</td><td>Optics-</td><td>- (None)</td><td>S:t Eskil&hellip;</td></tr>
<tr><td>2</td><td>96.64</td><td>7.5567</td><td>90</td><td>11.91</td>
    <td>Stefan</td><td>Anelof</td><td>Optics-</td><td>- (None)</td><td>Team ONYX</td></tr>
</table></body></html>"""

from ipsc.ssi_public import parse_stage_table  # noqa: E402

got = parse_stage_table(_HTML)
assert len(got) == 2, got
win = got[0]
assert (win.first_name, win.last_name) == ("Aleks", "Tudzarovski")
assert win.division == "Optics" and win.power_factor == "Minor", (win.division, win.power_factor)
assert win.category == "", win.category
assert win.hit_factor == 7.8193 and win.time == 11.51

# Optics is not Production Optics, so a faster Production Optics shooter does not take the win.
faster = PublicRow(first_name="Someone", last_name="Else", division="Production Optics", hit_factor=9.9)
assert placings(got + [faster], win) == (1, 2, 2, 3), placings(got + [faster], win)
print("stage page: a win in Optics stays a win, with Production Optics in the field")

# The club cell has run out of room - which is why it is read for display only, never applied.
assert win.club.endswith("\u2026"), win.club
print("stage page: the club cell is cut off mid-word, so it is never written to the stage")

# --- the combined standing is the match's own, not one worked out again -----------------------
me = PublicRow(first_name="Aleks", last_name="Tudzarovski", division="Optics", hit_factor=7.8193)
me.comb_place, me.comb_of = 4, 31
field2 = [me, PublicRow(first_name="B", last_name="B", division="Optics", hit_factor=5.0)]
assert placings(field2, me) == (1, 2, 4, 31), placings(field2, me)
print("placings: combined comes from the combined page, division from the division page")
