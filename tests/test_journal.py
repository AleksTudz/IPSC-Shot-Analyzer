"""The training log: each run once, what to train, and habits only when there is enough to go by."""
import json
import os
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import journal, review, scoring
from ipsc.journal import Log, entry_of
from ipsc.models import Project, Shooter, Track

tmp = Path(tempfile.mkdtemp())
rnd = random.Random(5)


def stage(n, name=("Ann", "Berg"), match="Spring", marked=True, bad_after_move=0.0, bad=0.15, slow=1.0):
    """A run of three positions with two shots on each of four targets."""
    t, at, kinds = Track(video_path=f"/v/{match}{n}{name[1]}.mp4", beep_time=5.0), 1.5, []
    shots = []
    for p in range(3):
        at += 2.0 if p else 0.0
        for k in range(4):
            for two in range(2):
                if shots and not (p and k == 0 and two == 0):
                    at += (0.22 if two else 0.5) * slow * rnd.uniform(0.95, 1.05)
                shots.append(5.0 + at)
                first = p and k == 0 and two == 0
                kinds.append("C" if rnd.random() < (bad_after_move if first else bad) else "A")
    t.set_shots(shots)
    s = t.shooter = Shooter(first_name=name[0], last_name=name[1], discipline="Optics", alpha=kinds.count("A"),
                            charlie=kinds.count("C"))
    s.score, s.stage_best_hf = scoring.ipsc_points(s), 15.0
    if marked:
        for i, k in enumerate(kinds):
            review.mark(t, i, k)
    return Project(mode="hud", tracks=[t], match_name=match, stage_no=str(n), stage_name=f"Number {n}")


# --- a run is there once, corrected in place, and stays out when taken out
log = Log(tmp / "log.json")
p = stage(1)
assert log.add_project(p) == 1 and log.add_project(p) == 0 and len(log.entries) == 1
p.tracks[0].beep_time += 0.3
p.tracks[0].shooter.alpha -= 1
assert log.add_project(p) == 1 and len(log.entries) == 1, "the same run after a correction"
log.save()
again = Log(tmp / "log.json")
assert again.entries == log.entries
e = next(iter(again.entries.values()))
assert abs(e.track().hit_factor() - p.tracks[0].hit_factor()) < 1e-4 and review.marks(e.track()) == review.marks(p.tracks[0])
assert [(q.first, q.last) for q in review.places(e.track())] == [(q.first, q.last) for q in review.places(p.tracks[0])]
again.remove([e.id])
assert again.add_project(p) == 0 and not again.entries, "taken out by hand: it doesn't come back by itself"
assert again.add_project(p, by_hand=True) == 1
assert entry_of(Project(tracks=[Track(beep_time=1.0)]), Track(beep_time=1.0)) is None
(tmp / "bad.json").write_text("{oops")
b = Log(tmp / "bad.json")
b.add_project(p)
b.save()
assert (tmp / "bad.damaged.json").read_text() == "{oops" and len(Log(tmp / "bad.json").entries) == 1

# --- a folder of saved stages, a broken one among them
d = tmp / "stages" / "deep"
d.mkdir(parents=True)
for i in range(4):
    (d / f"s{i}.ipsc.json").write_text(stage(i, match="Folder").to_json(), encoding="utf-8")
(d / "x.ipsc.json").write_text("nonsense")
f = Log(tmp / "f.json")
assert f.read_folder(str(tmp / "stages")) == (4, 5) and f.read_folder(str(tmp / "stages")) == (0, 5)

# --- people: two spellings can be made one
f.add_project(stage(9, ("Ann", "Bergh")))
assert [r[2] for r in f.people()] == [4, 1]
f.join("ann bergh", "ann berg")
assert [(r[1], r[2]) for r in f.people()] == [("Ann Berg", 5)] and len(f.of("ann berg")) == 5
f.save()
assert Log(tmp / "f.json").people() == f.people()
assert len(f.of("ann berg", match="Folder")) == 4

# --- what to train adds up over the stages, and points where the loss is
es = [entry_of(q, q.tracks[0]) for q in (stage(i, bad=0.6) for i in range(8))]
rows = journal.to_train(es)
assert rows[0]["key"] == "alpha" and rows[0]["on"] == rows[0]["of"] == 8 and all(r["gain"] > 0 for r in rows)
clean = journal.to_train([entry_of(q, q.tracks[0]) for q in (stage(i, bad=0) for i in range(8))])
assert not any(r["key"] in ("alpha", "extra", "penalties", "reload") for r in clean)

# --- habits: found when there is one, not when there isn't, and never from guesses or too little
yes = [entry_of(q, q.tracks[0]) for q in (stage(i, bad_after_move=0.8, bad=0.1) for i in range(15))]
h = journal.habits(yes)
assert h["enough"] and h["found"][0]["key"] == "move" and h["found"][0]["share"] > 60, h
assert "irst shot in a new position" in journal.say(h["found"][0])
wrong = sum(bool(journal.habits([entry_of(q, q.tracks[0]) for q in (stage(i, bad_after_move=0.2, bad=0.2) for i in range(15))])["found"])
            for _ in range(60))
print(f"called a habit where there was none: {wrong} of 60")
assert wrong <= 6
assert not journal.habits(yes[:2])["enough"]
assert journal.habits([entry_of(q, q.tracks[0]) for q in (stage(i, marked=False) for i in range(15))])["shots"] == 0
assert abs(journal._chance(8, 10, 1, 10) - 0.0054775) < 1e-5            # a textbook value

# --- getting faster is seen, and noise is not
fast = [journal.figures(entry_of(q, q.tracks[0]))["transition"] for q in (stage(i, slow=1.3 - 0.04 * i) for i in range(12))]
t = journal.trend(fast, "transition")
assert t["sure"] and t["better"] and t["change"] < 0
flat = [journal.figures(entry_of(q, q.tracks[0]))["transition"] for q in (stage(i) for i in range(12))]
assert abs(journal.trend(flat, "transition")["change"]) < 0.03 and journal.trend(flat[:4], "transition") is None
assert json.loads((tmp / "f.json").read_text())["version"] == 1
print("the training log")

# --- the tab
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])
said = []
for k in ("information", "warning"):
    setattr(QMessageBox, k, staticmethod(lambda *a, **q: said.append(a[2])))
QMessageBox.question = staticmethod(lambda *a, **q: QMessageBox.Yes)
from ipsc.ui.journal_tab import JournalTab  # noqa: E402


class Main(QWidget):
    project, project_path, opened = None, "", ""

    def n_tracks(self):
        return 1

    def open_stage_file(self, f):
        self.opened = f


m, big = Main(), Log(tmp / "big.json")
w = JournalTab(m, big)
w.reload()
assert "empty" in w.head.text()
m.project = Project(tracks=[Track(beep_time=1.0)])
w._add_this()
assert "can't go in the log" in said[-1]
m.project = stage(1)
w._add_this()
assert w.who.count() == 1 and w.table.rowCount() == 1 and "hint" in w.n_train.text()
for i in range(15):
    q = stage(i, bad_after_move=0.8, bad=0.1, match="Autumn" if i > 7 else "Summer")
    big.add_project(q, str(d / "s1.ipsc.json"))
w.reload()
assert "16 stages" in w.head.text() and "first shot in a new position" in w.habits.text().lower() and len(w.bars.rows) > 3
for i in range(w.figure.count()):
    w.figure.setCurrentIndex(i)
    w.trend.grab(), w.bars.grab()
w.match.setCurrentIndex(w.match.findData("Autumn"))
assert "7 stages" in w.head.text() and w.table.rowCount() == 7
w._double(w.table.item(0, 2))
assert m.opened.endswith("s1.ipsc.json")
w.table.item(0, 0).setText("2026-01-02")
assert "2026-01-02" in (tmp / "big.json").read_text()
w.table.item(0, 0).setText("rubbish")
w.table.selectRow(0)
w._remove()
assert "6 stages" in w.head.text() and len(Log(tmp / "big.json").entries) == 15
print("the tab as well")
