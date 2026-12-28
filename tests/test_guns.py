"""Stages with more than one weapon: which shot had which, the time to change, and hits for each."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import inspect  # noqa: E402

import numpy as np  # noqa: E402

from ipsc import guns, journal, overlay, review, scoring  # noqa: E402
from ipsc.media import VideoInfo  # noqa: E402
from ipsc.models import MODE_HUD, Project, Shooter, Track  # noqa: E402
from ipsc.theme import Element  # noqa: E402

P, R, OWN = ("pistol", ""), ("rifle", ""), ("shotgun", "Bertil")


def run():
    t = Track(video_path="x.mp4", shooter=Shooter("Anna", "Berg", alpha=9, charlie=3), beep_time=1.0)
    t.set_shots([2.0, 2.25, 2.8, 3.05, 5.0, 5.2, 5.7, 5.9, 6.4, 6.6, 7.1, 7.3])
    t.shooter.score = scoring.ipsc_points(t.shooter)
    return t


# --- from which shot
t = run()
assert guns.used(t) == [] and guns.changes(t) == {} and review.before(t) == {}
base = review.totals(t)
guns.use_from(t, 0, P)
assert guns.used(t) == [P] and guns.changes(t) == {} and review.totals(t) == base, "one weapon changes nothing"
review.set_pause(t, 4, "R")
guns.use_from(t, 4, R)
assert guns.of_shots(t) == [P] * 4 + [R] * 8 and guns.changes(t) == {4: R}
assert review.pauses(t) == {} and review.before(t) == {4: "G"}, "it was no reload after all"
guns.use_from(t, 8, OWN)
guns.use_from(t, 10, P)
assert guns.used(t) == [P, R, OWN] and list(guns.changes(t)) == [4, 8, 10]
guns.use_from(t, 10, OWN)
assert list(guns.changes(t)) == [4, 8], "the same weapon again is no change"
guns.use_from(t, 8, None)
assert guns.of_shots(t) == [P] * 4 + [R] * 8
back = Project.from_json(Project(tracks=[t]).to_json()).tracks[0]
assert guns.of_shots(back) == guns.of_shots(t)
q = run()
guns.use_from(q, 6, R)
assert guns.of_shots(q) == [None] * 6 + [R] * 6 and guns.changes(q) == {}, "what was used before hasn't been said"
q.set_shots([s for s in q.shots if s != 5.7])
assert guns.of_shots(q).index(R) == 6, "a shot taken away moves it to the next one"

# --- the time it took
assert abs(sum(review.totals(t).values()) - t.final_time()) < 1e-9
assert review.sorts(t)[4] == "move" and review.gun_changes(t)[0]["moving"], "a long pause: on the way"
review.say_before(t, 4, "F")                        # no, standing
assert review.sorts(t)[4] == "gun" and abs(review.totals(t)["gun"] - 1.95) < 1e-9
assert overlay.before_shots(t) == {4: "G"}
assert 4 not in review.maybe_reloads(t) and 1.95 not in [round(x, 2) for x in review.inner(t)]
t.rounds_in_gun = 8
assert review.maybe_reloads(t) == [], "the other one was loaded"
b = review.Bench(t)
assert b.run(review.WhatIf(gun_s=0.3))[1] < b.real()[1] and any(w.gun_s for _, w, _ in b.ideas())

# --- hits
sh = t.shooter
assert guns.hits(t, P) is None and not guns.off(t)
guns.set_hits(t, P, "A", 4)
assert guns.off(t) and (sh.alpha, sh.charlie) == (9, 3), "a result that was entered isn't changed"
guns.set_hits(t, R, "A", 5), guns.set_hits(t, R, "C", 3)
assert not guns.off(t) and guns.hits(t, R) == {"A": 5, "C": 3, "D": 0, "M": 0}
guns.set_hits(t, R, "D", 1)
assert sh.delta == 1 and sh.score == scoring.ipsc_points(sh), "from here they follow"
q = run()
q.shooter.alpha = q.shooter.charlie = 0
q.shooter.score = 0
guns.use_from(q, 0, P), guns.use_from(q, 4, R)
guns.set_hits(q, P, "A", 4), guns.set_hits(q, R, "C", 8)
assert (q.shooter.alpha, q.shooter.charlie) == (4, 8), "entered only here"
q = run()
guns.use_from(q, 0, P), guns.use_from(q, 4, R)
for i in range(12):
    review.mark(q, i, "C" if i in (1, 5, 6) else "A")
assert guns.hits(q, P) == {"A": 3, "C": 1, "D": 0, "M": 0} and guns.hits(q, R)["C"] == 2, "from the marked shots"
f = guns.facts(t)
assert [x["shots"] for x in f] == [4, 8] and abs(f[0]["split"] - 0.25) < 1e-9 and abs(f[1]["split"] - 0.2) < 1e-9
assert [x["shots"] for x in guns.facts(t, 5)] == [4, 1]

# --- the training log
pr = Project(mode=MODE_HUD, tracks=[t], stage_name="Two guns", sport="SRA")
e = journal.entry_of(pr, t)
assert guns.of_shots(e.track()) == guns.of_shots(t) and abs(journal.figures(e)["gun"] - 1.95) < 1e-9
assert "gun" in [r["key"] for r in journal.to_train([e])]

# --- on the video
vals = {"path": "x.mp4", "width": 1280, "height": 720, "fps": 30.0, "duration": 9.0, "frames": 270}
info = VideoInfo(**{k: vals.get(k, 0) for k in inspect.signature(VideoInfo).parameters})
black = [np.zeros((720, 1280, 3), np.uint8)]


def picture(track, tau, *more):
    p = Project(mode=MODE_HUD, tracks=[track], stage_name="Two guns")
    p.theme.elements += more
    c = overlay.Composer(p, [info])
    c.compose(tau, black)
    return bytes(c.compose(tau, black).constBits())


plain = run()
one = run()
guns.use_from(one, 4, R)
assert picture(plain, 2.0) == picture(one, 2.0) != picture(one, 5.0), "nothing is shown before it is known"
assert picture(plain, 3.0) == picture(plain, 3.0, Element("guns", 0.986, 0.42, align="right")), "no weapons, no box"
assert picture(t, 3.0) != picture(t, 3.0, Element("guns", 0.986, 0.42, align="right"))

# --- the windows
from ipsc import settings  # noqa: E402
from ipsc.ui.gun_picker import OwnGuns, choices, own  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402

d = OwnGuns()
d.name.setText("  Bertil ")
d.shape.setCurrentIndex(d.shape.findData("shotgun"))
d.add()
assert d.added == OWN and own() == [OWN] and OWN in choices() and settings.AppSettings.load().own_guns == [list(OWN)]
m = MainWindow()
m.project = Project(mode=MODE_HUD, tracks=[run()], sport="SRA")
m.infos = [info]
m.refresh()


def track():
    return m.project.tracks[0]


def pick(i, gun):
    sub = next(a.menu() for a in m.before_menu(i).actions() if a.menu())
    next(a for a in sub.actions() if a.data() == (guns.key(gun) if gun else "same")).trigger()


pick(0, P), pick(4, R)
assert guns.used(track()) == [P, R]
m.open_analysis()
w = m.analysis
w._pick(8)
w.gun.setCurrentIndex(next(k for k in range(w.gun.count()) if w.gun.itemData(k) == list(OWN)))
w._gun_chosen(w.gun.currentIndex())
assert guns.changes(track()) == {4: R, 8: OWN} and w.gun_table.rowCount() == 3
assert not w.b_pause["R"].isEnabled() and w.b_pause["F"].isEnabled()
w.gun_table.cellWidget(2, 4).setValue(4)
app.processEvents()
assert guns.hits(track(), OWN)["A"] == 4 and guns.off(track()) and not w.b_gun_use.isHidden()
w.b_gun_use.click()
assert track().shooter.alpha == 4 and not guns.off(track())
m.undo(), m.undo(), m.undo()
assert guns.used(track()) == [P, R] and track().shooter.gun_hits == {}
d.list.setCurrentRow(0)
d.remove()
assert own() == []
print("OK", flush=True)
os._exit(0)
