"""Steel: seen to fall, pointed out, scored and remembered.   python tests/test_steel.py"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cv2                                                  # noqa: E402
import numpy as np                                          # noqa: E402
from ipsc import aimed, journal, review, scoring, steel     # noqa: E402
from ipsc.models import Project, Track                      # noqa: E402

# ------------------------------------------------------------------ a drawn range: a popper, a plate and a paper target
W, H, FPS = 1280, 720, 30
rng = np.random.default_rng(4)
wall = cv2.resize(rng.integers(40, 110, (90, 180, 3), dtype=np.uint8), (1900, 1000), interpolation=cv2.INTER_CUBIC)
wall = cv2.add(wall, rng.integers(0, 14, wall.shape, dtype=np.uint8))
SPOTS = {"popper": ((700, 420), (9, 25), (40, 220, 230)), "plate": ((860, 430), (9, 9), (235, 235, 235)),
         "paper": ((1020, 410), (34, 43), (120, 160, 200))}
SHOTS, AIMED = [1.0, 2.0, 3.0, 4.0], ["popper", "plate", "paper", "paper"]
DOWN = {"popper": 1.35, "plate": 2.15}
OFF = (-0.04, -0.10)


def view(t):
    """Where the head looks: the top left corner of the picture on the wall, a little unsteady."""
    k = min(3, int(np.searchsorted(SHOTS, t)))
    x = SPOTS[AIMED[k]][0][0]
    a = SPOTS[AIMED[max(0, k - 1)]][0][0]
    f = np.clip((t - (SHOTS[k] - 0.75)) / 0.35, 0, 1)
    return a + (x - a) * f - 560 + 4 * np.sin(9 * t), 60 + 3 * np.cos(7 * t)


def gun_at(t):
    k = min(3, int(np.searchsorted(SHOTS, t)))
    (x, y), vx, vy = SPOTS[AIMED[k]][0], *view(t)
    return (x - vx) / W - OFF[0], (y - vy) / W - OFF[1]


def picture(t):
    g = wall.copy()
    for kind, ((x, y), (a, b), col) in SPOTS.items():
        if t < DOWN.get(kind, 99):
            cv2.fillPoly(g, [np.round(steel.lay(kind, a, b) + [x, y]).astype(np.int32)], col, cv2.LINE_AA)
        elif kind == "plate":
            cv2.ellipse(g, (x, y), (a, 2), 0, 0, 360, (90, 90, 90), -1, cv2.LINE_AA)
    vx, vy = view(t)
    g = cv2.warpAffine(g, np.float32([[1, 0, -vx], [0, 1, -vy]]), (W, H))
    for s in SHOTS:                                     # brass that flies past
        if 0 < t - s < 0.25:
            cv2.ellipse(g, (int(560 + 900 * (t - s)), int(330 - 500 * (t - s))), (12, 4), 30, 0, 360, (60, 190, 250), -1)
    x, y = gun_at(t)
    cv2.rectangle(g, (int(x * W - 40), int(y * W - 40)), (int(x * W + 40), H), (25, 25, 25), -1)
    return g


class Gun:
    """Knows where the gun is without looking."""

    def peaks(self, f, n):
        ys, xs = np.nonzero((np.abs(f.astype(int) - 25).max(2) < 4)[:, :])
        return [(1.0, float(np.median(xs)) / W, float(ys.min() + 40) / W)] if len(xs) > 2000 else []


film = [(i / FPS, picture(i / FPS)) for i in range(int(4.7 * FPS))]
seen, _ = steel.look(lambda a, b: [q for q in film if a - 1e-6 <= q[0] <= b + 1e-6], Gun(), SHOTS, aim=OFF)
near = lambda n: [f for f in seen[n][1] if np.hypot(f.x - seen[n][0][0] - OFF[0], f.y - seen[n][0][1] - OFF[1]) < 0.03]    # noqa: E731
assert near(0) and abs(near(0)[0].at - DOWN["popper"]) < 0.08, seen[0]
assert near(1) and abs(near(1)[0].at - DOWN["plate"]) < 0.08, seen[1]
assert not near(2) and not near(3), "paper doesn't fall, and brass isn't steel"
print(f"a popper and a plate seen to fall, {near(0)[0].at - 1:.2f} and {near(1)[0].at - 2:.2f} s after their shots; brass and paper don't count")

t = 0.9
for kind, n in (("popper", 0), ("plate", 1), ("paper", 2)):
    t = SHOTS[n] - 0.1
    (x, y), (a, b), _ = SPOTS[kind]
    vx, vy = view(t)
    spot = ((x - vx + 5) / W, (y - vy - 4) / W)
    got = steel.fit(picture(t), spot, kind, 0.014)
    assert np.hypot(got[0][0] * W - (x - vx), got[0][1] * W - (y - vy)) < 5 and 0.65 < got[0][2] * W / a < 1.5, (kind, got, a)
    # a round plate far off could as well be an octagon, so that is only said of one that fell
    fell = ("popper", "plate") if kind != "paper" else ("popper", "plate", "paper")
    assert steel.what(picture(t), spot, 0.014, fell, (0.004, 0.04))[0] == kind, kind
print("the outlines settle on a popper, a plate and a paper target, and tell them apart")

# ------------------------------------------------------------------ what each shot was at
tr = Track(beep_time=0.0)
tr.set_shots([1.0, 1.5, 2.0, 2.5, 3.0])
tr.shooter.alpha, tr.shooter.charlie = 3, 2
review.mark(tr, 0, "C")
review.set_target(tr, 0, "popper")
assert review.marks(tr)[0] == "A" and review.targets(tr)[0] == "popper", "steel is hit or it isn't"
review.set_target(tr, 1, "plate")
assert review.filled(tr) == ["A", "A", "A", "C", "C"] or review.filled(tr)[:2] == ["A", "A"] and review.filled(tr).count("C") == 2, review.filled(tr)
for i, k in enumerate("AACC", 1):
    review.mark(tr, i, k)
tr.shooter.power_factor = "Minor"
review.use_as_result(tr)
assert (tr.shooter.alpha, tr.shooter.charlie, tr.shooter.steel) == (3, 2, 2) and tr.shooter.score == 21, vars(tr.shooter)
tr.aimed = [{"t": 2.0, "g": [0.5, 0.3], "c": [[0.5, 0.2, 0.01, 0.01]], "pick": 0, "hand": 0, "was": -1, "since": None, "from": None, "kind": "plate"}]
assert review.targets(tr)[2] == "plate" and aimed.of(tr)[2].kind == "plate"
review.set_target(tr, 2, "paper")
assert review.targets(tr)[2] == "paper", "what the user says goes first"
pr = Project(tracks=[tr, Track()])
back = Project.from_json(pr.to_json()).tracks[0]
assert [list(q) for q in back.target_kinds] == tr.target_kinds and back.shooter.steel == 2
tr.shooter.first_name, tr.shooter.last_name, tr.shooter.official_time = "Åsa", "Ek", 3.0
e = journal.entry_of(pr, tr)
assert review.targets(e.track()) == review.targets(tr) and abs(journal.figures(e)["alpha_pct"] - 100 / 3) < 0.1, "one alpha of three on paper"
print("marked, counted as alphas, kept in the project, and left out of the share of alphas")

assert scoring.suits("charlie", "IPSC") and not scoring.suits("charlie", "IPSC", "steel") and scoring.suits("steel", "IPSC", "steel")
assert not scoring.suits("idpa_down", "IPSC") and not scoring.suits("charlie", "IDPA") and scoring.suits("run_time", "IDPA", "steel")

q = Track(beep_time=0.0)
q.set_shots([1.0, 1.5, 2.0])
review.hit_steel(q, 0)
review.set_target(q, 1, "popper")
review.hit_steel(q, 1)
review.mark(q, 2, "A")
assert review.marks(q) == ["A"] * 3 and review.targets(q) == ["steel", "popper", ""] and review.seen_as(q, review.marks(q)) == ["S", "S", "A"]
assert review.steel_hits(q) == 2 and review.place_facts(q, review.places(q)[0])["steel"] == 2
q.aimed = [{"t": 1.0, "g": [0.5, 0.3], "c": [[0.5, 0.2, 0.01, 0.02]], "pick": 0, "hand": 0, "was": -1, "since": None, "from": None, "kind": "popper"}]
assert review.targets(q)[0] == "popper", "said to be steel, and seen to be a popper"

# ------------------------------------------------------------------ corrections by kind, and the memory
tr.aimed = [{"t": s, "g": [0.5, 0.3], "c": [], "pick": -1, "hand": 0, "was": -1, "since": None, "from": None, "p": s} for s in tr.sorted_shots()]
img = picture(0.9)
tr.video_path = "two.mp4"
(x, y), _, _ = SPOTS["popper"]
spot = ((x - view(0.9)[0]) / W, (y - view(0.9)[1]) / W)
aimed.correct(tr, 0, spot, img, "popper")
r = tr.aimed[0]
assert r["kind"] == "popper" and r["hand"] and r["c"][r["pick"]][3] > 2 * r["c"][r["pick"]][2], r
assert sum(map(len, aimed.taste().looks.values())) == 1
assert sum(map(len, aimed.Taste().looks.values())) == 1, "kept on disk"
aimed.taste().put_place("åsa ek", "one.mp4|1.0", [-0.03, -0.09, "AAAA", 2.0, 1.0])
assert [q[:2] for q in aimed.usual(tr)] == [[-0.03, -0.09]]
tr.shooter.last_name = "Berg"
assert aimed.usual(tr) == [], "somebody else holds the gun another way"
aimed.taste().forget()
aimed.learn(tr)
assert not aimed.taste().looks and not aimed.taste().places, "forgotten is forgotten"
print("a popper pointed out gets its outline and is learned; the aim is remembered for each shooter; and forgotten on request")

# ------------------------------------------------------------------ in the windows
from PySide6.QtWidgets import QApplication              # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc.ui.overlay_editor import OverlayEditor, shown_in  # noqa: E402
from ipsc.media import VideoInfo                        # noqa: E402
from ipsc.ui.score_panel import ScorePanel              # noqa: E402

sp = ScorePanel()
sp.set_tracks([tr], "IPSC")
sp.spins["steel"].setValue(4)
assert (tr.shooter.alpha, tr.shooter.steel) == (4, 4), "a fourth on steel is a fourth alpha"
sp.spins["alpha"].setValue(1)
assert tr.shooter.steel == 1
pr = Project(tracks=[tr, Track()])
th = pr.theme
assert shown_in(pr, th, "logo1") == []
tr.shooter.logo_id = "logo1"
th.end.show_logo = True
assert "on the end screen" in shown_in(pr, th, "logo1")
tr.shooter.logo_id, tr.shooter.sponsor_ids = "", ["logo1"]
th.end.show_sponsors = False
assert not any("end screen" in q for q in shown_in(pr, th, "logo1"))
ed = OverlayEditor(pr, [None, None], [VideoInfo("", 1280, 720, 30.0, 300)] * 2, 1.0)
keys = lambda cb: [cb.itemData(i) for i in range(cb.count())]       # noqa: E731
assert "charlie" in keys(ed.stat_cbs[0]) and not any(k and k.startswith(("idpa", "dmr")) for k in keys(ed.stat_cbs[0]))
ed.target_cb.setCurrentIndex(ed.target_cb.findData("steel"))
assert "charlie" not in keys(ed.stat_cbs[0]) and "steel" in keys(ed.stat_cbs[0]) and "run_time" in keys(ed.stat_cbs[0])
ed.target_cb.setCurrentIndex(ed.target_cb.findData("ipsc"))
assert "charlie" in keys(ed.stat_cbs[0])
from ipsc.ui.main_window import MainWindow              # noqa: E402
m = MainWindow()
m.show_shot = lambda *a: None
q.aimed, q.target_kinds, q.shot_marks = [], [], []
m.project = Project(tracks=[q])
m.open_analysis()
w = m.analysis
w._pick(0)
w.kinds.b["S"].click()
assert review.seen_as(q, review.marks(q))[0] == "S" and w.sel == 1, "on to the next, as with the others"
w._pick(0)
assert w.kinds.b["S"].isChecked() and not w.kinds.b["A"].isChecked() and w.kinds.b["C"].isEnabled()
w.kinds.b["C"].click()
assert review.marks(q)[0] == "C" and review.targets(q)[0] == "", "changed one's mind"
print("steel in the score, only what fits in the overlay, and where a logo is to be seen")
os._exit(0)
