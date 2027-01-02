"""Which target each shot was aimed at: a drawn film with known targets, corrections and what they teach, and the analysis."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ipsc import aim, aimed, journal, review  # noqa: E402
from ipsc.media import ffmpeg_exe  # noqa: E402
from ipsc.models import CAMERA_TOPDOWN, MODE_HUD, Project, Shooter, Track  # noqa: E402

tmp = Path(tempfile.mkdtemp())
W, H, FPS, BEEP = 1280, 720, 30, 0.6
shots = [1.6, 1.85, 2.6, 2.85, 3.7, 3.95]
# where on the wall the targets are, and half their width; the shots go in pairs at 0, 1, 2. The last one is never shot at.
targets = [(900, 330, 46), (1260, 340, 30), (700, 325, 46), (1060, 300, 40)]
moves = [(0, None, None), (1, 1.95, 2.25), (2, 2.95, 3.35)]


def ease(t, a, b):
    k = np.clip((t - a) / (b - a), 0, 1)
    return k * k * (3 - 2 * k)


def octagon(img, x, y, r, col):
    a = np.radians(22.5 + 45 * np.arange(8))
    cv2.fillPoly(img, [np.array(np.c_[x + r * 1.08 * np.cos(a), y + 1.25 * r * 1.08 * np.sin(a)] * 16, np.int32)], col, cv2.LINE_AA, 4)


def film(path):
    rng = np.random.default_rng(4)
    wall = cv2.resize(rng.integers(40, 95, (90, 260, 3), np.uint8), (2400, 900), interpolation=cv2.INTER_CUBIC)
    for _ in range(330):                                # planks and posters: nothing round
        x, y, w, h = (int(v) for v in rng.integers((0, 0, 30, 6), (2400, 900, 190, 26)))
        cv2.rectangle(wall, (x, y), (x + w, y + h), tuple(int(v) for v in rng.integers(20, 120, 3)), -1)
    for x, y, r in targets:
        cv2.rectangle(wall, (x - 75, y - 90), (x + 75, y + 90), (38, 34, 32), -1)
        octagon(wall, x, y, r, (105, 150, 190))
    p = subprocess.Popen([ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for i in range(int(5.0 * FPS)):
        t = i / FPS
        g = np.array(targets[0][:2], float) + [0, 260 * (1 - ease(t, 0.7, 1.15))]        # drawn, up to the first
        eye = float(targets[0][0])
        for (a, *_), (b, u, v) in zip(moves, moves[1:]):
            d = np.array(targets[b][:2], float) - targets[a][:2]
            g = g + d * ease(t, u, v)
            eye += d[0] * ease(t, u - 0.08, v - 0.1)
        left, top = eye - 590 + 8 * np.sin(2 * t), 40 + 5 * np.sin(1.3 * t)
        img = cv2.warpAffine(wall, np.float32([[1, 0, -left], [0, 1, -top]]), (W, H))
        since = min([t - s for s in shots if t >= s] or [9])
        x, y = g[0] - left + 45, g[1] - top + 125 - (30 * np.exp(-since / 0.045) if since < 0.3 else 0)
        S = lambda a, b: (int((x + 2 * a) * 16), int((y + 2 * b) * 16))             # noqa: E731
        k = dict(lineType=cv2.LINE_AA, shift=4)
        cv2.fillPoly(img, [np.array([S(-14, 40), S(14, 40), S(90, 260), S(-90, 260)], np.int32)], (45, 40, 38), **k)
        cv2.ellipse(img, S(0, 34), (48 * 16, 52 * 16), 0, 0, 360, (130, 160, 215), -1, **k)
        cv2.rectangle(img, S(-9, -4), S(9, 34), (28, 26, 26), -1, **k)
        cv2.rectangle(img, S(-13, -26), S(13, -3), (20, 20, 20), 6, **k)
        p.stdin.write(np.clip(img + rng.normal(0, 3, img.shape), 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    assert p.wait() == 0


f = str(tmp / "run.mp4")
film(f)
spot = [shots[0], (590 + 45) / W, (330 - 40 + 125 - 28) / W]


def fresh(marked=shots):
    t = Track(video_path=f, shooter=Shooter("Anna", "Berg", alpha=6), beep_time=BEEP)
    t.set_shots(list(marked))
    t.place_by_hand = True
    for i in (2, 4):
        if i < len(marked):
            review.set_pause(t, i, "T")
    return t


t = fresh()
looked = []
frames = aim.iter_frames


def spy(path, a, b, **k):
    looked.append((a, b))
    return frames(path, a, b, **k)


aim.iter_frames = spy
phases, rows, off = aimed.measure(f, shots, BEEP, aim.wanted(t), spot)
aim.iter_frames = frames
assert len(looked) == 1, "the film is opened once"
assert min(a for a, _ in looked) >= BEEP - 1e-9 and max(b for _, b in looked) <= shots[-1] + 0.71, "from the beep to the last shot, and the moment steel needs to fall"
t.aimed, t.aim_off = rows, list(off)
aim.keep(t, phases)
seen = aimed.of(t)
print("seen", {i: (round(q.size * W / 2), q.held and round(q.held, 2), q.whole, q.why) for i, q in seen.items()}, "off", off)
assert len(seen) == 6 and all(q.held is not None for q in seen.values())
for i, q in seen.items():
    assert abs(q.size * W / 2 - targets[i // 2][2]) < 5, (i, q.size * W / 2)
# the aim is over the edge some time before the move is done, and stays until the shot
for i, (b, u, v) in zip((2, 4), moves[1:]):
    a = targets[moves[i // 2 - 1][0]]
    far = np.hypot(targets[b][0] - a[0], targets[b][1] - a[1])
    q = np.linspace(u, v, 4000)
    on = q[(1 - ease(q, u, v)) * far < aimed.EDGE * targets[b][2]][0]
    assert not seen[i].whole and abs(seen[i].held - (shots[i] - on)) < 2.1 / FPS, (i, seen[i].held, shots[i] - on)
assert seen[1].whole and seen[3].whole and seen[5].whole and list(aimed.first_ones(t)) == [0, 2, 4]
print("the right targets, and when")

# --- the shots in the main window decide
t.set_shots([s for s in shots if s != shots[3]])
assert len(aimed.of(t)) == 5 and [round(q.size * W / 2 / 5) for q in aimed.of(t).values()] == [9, 9, 6, 9, 9], "a shot taken away has no target"
t.set_shots(shots)
t.stop_time = shots[3] + 0.01
assert list(aimed.of(t)) == [0, 1, 2, 3], "nothing after the last shot"
t.stop_time = None
t.beep_time = 1.7
assert list(aimed.of(t)) == [0, 1, 2, 3, 4] and aimed.of(t)[0].row["t"] == shots[1], "nothing before the beep"
t.beep_time = BEEP
t.set_shots([*shots[:2], 2.64, *shots[3:]])
assert abs(aimed.of(t)[2].held - seen[2].held - 0.04) < 1e-6, "a shot moved a little: the moment stays in the film"
t.set_shots(shots)
back = Project.from_json(Project(tracks=[t]).to_json()).tracks[0]
assert aimed.of(back).keys() == seen.keys() and aimed.of(back)[2].held == seen[2].held and back.aim_off == t.aim_off
print("the shots decide")

# --- corrections, and what they teach
learned = aimed.taste()
assert learned.n == 0
c = lambda x, like: [x, 0.20, 0.03, 0.036, *like]      # noqa: E731
TARGET, POSTER = [0, 0, .7, 1, .3, 0, 0, 1.6, 1.2], [0, .2, .5, 1, .9, 1.5, 0, -1.4, 1.2]


def made(name, n=6, dx=0.0):
    """A poster near where the gun points, and the target a little further off."""
    q = Track(video_path=name, beep_time=0.5)
    q.set_shots([1.0 + k for k in range(n)])
    q.aimed = [{"t": 1.0 + k, "g": [0.5, 0.3], "c": [c(0.47 + dx, POSTER), c(0.43 + dx, TARGET)], "pick": -1, "hand": 0, "was": -1,
                "since": 1.0 + k - 0.3, "from": float(k)} for k in range(n)]
    return q


q = made("one.mp4")
q.aim_off = list(aimed._offset(q.aimed))
aimed._choose(q.aimed, q.aim_off)
for r in q.aimed:
    r["since"] = r["t"] - 0.3
first = [r["pick"] for r in q.aimed]
assert set(first) <= {0, 1} and len(set(first)) == 1
wrong, right = first[0], 1 - first[0]
redo = aimed.correct(q, 0, (q.aimed[0]["c"][right][0], 0.20))
assert q.aimed[0]["hand"] == 1 and q.aimed[0]["pick"] == right and learned.n == 2, learned.rows
assert [r["pick"] for r in q.aimed] == [right] * 6, "one correction put the others right too"
assert redo == [0, 1, 2, 3, 4, 5] and all(r["since"] is None for r in q.aimed if r["hand"])
# another video: what was learned decides between two that are equally near
if right == 0:
    TARGET, POSTER = POSTER, TARGET
other = made("two.mp4")
for r in other.aimed:
    r["c"] = [c(0.46, POSTER if right == 1 else TARGET), c(0.44, TARGET if right == 1 else POSTER)]
aimed._choose(other.aimed, (-0.05, -0.10))
assert {tuple(r["c"][r["pick"]][4:]) for r in other.aimed} == {tuple(q.aimed[0]["c"][right][4:])}, "the next video is better from the start"
only = aimed.Taste(tmp / "one.json")
only.put("x", [[0, *TARGET]])
assert -0.3 < only(c(0.4, TARGET)) < 0, "one correction only nudges"
only.put("x", [[0, *POSTER]] * 20 + [[1, *TARGET]] * 20)
assert only(c(0.4, POSTER)) < -1.5 and only(c(0.4, TARGET)) > 1.5, "many decide"
# not there at all
aimed.correct(q, 2, None)
assert aimed.of(q)[2].why == "said" and aimed.of(q)[2].by_hand and aimed.of(q)[2].held is None
# somewhere nothing was found
aimed.correct(q, 3, (0.60, 0.25))
assert abs(aimed.of(q)[3].size - 0.06) < 1e-6 and len(q.aimed[3]["c"]) == 3
n = learned.n
assert aimed.Taste(learned.path).n == n, "kept for the next time the app is started"
undone = made("one.mp4")
aimed.learn(undone)
assert learned.n == 0 and learned.w is None, "taken back: what it taught is gone too"
learned.path.write_text("{ broken", encoding="utf-8")
assert aimed.Taste(learned.path).n == 0
for k in range(400):
    learned.put(str(k), [[1, *TARGET]] * 5)
assert learned.n <= aimed.Taste.MOST and "399" in learned.rows
learned.forget()
assert learned.n == 0 and json.loads(learned.path.read_text(encoding="utf-8"))["runs"] == {}
aimed.learn(q)
assert learned.n == 0 or all(r not in learned.dropped.get("one.mp4|0.5", []) for v in learned.rows.values() for r in v)
aimed._taste = aimed.Taste(tmp / "t.json")
aimed.learn(q)
n = aimed.taste().n
assert n
aimed.taste().forget()
aimed.learn(q)
assert aimed.taste().n == 0, "forgotten stays forgotten when the same project is opened again"
aimed._taste = aimed.Taste(tmp / "t2.json")
print("learns from corrections")

# --- what if, and over time
b = review.Bench(t)
assert list(b.held) == [0, 2, 4]
t.shooter.score, t.shooter.official_time = 30.0, 0.0
b = review.Bench(t)
p0, t0, h0 = b.real()
assert abs(t0 - b.run(review.WhatIf(aim_s=0.05))[1] - 0.15) < 1e-6, "three new targets"
assert b.run(review.WhatIf(aim_s=9, transition_pct=100, first_s=9))[1] >= 0.1
assert any(w.aim_s for _, w, _ in b.ideas())
log = journal.Log(tmp / "log.json")
for n in range(8):
    q = fresh()
    q.video_path = f"{n}.mp4"
    q.set_shots([1.6, 1.8, 2.6, 2.8, 3.7, 3.9, 4.8, 5.0])
    for i in (2, 4, 6):
        review.set_pause(q, i, "T")
    q.aimed = [{"t": s, "g": [.5, .3], "c": [[.47, .2, .02 if i in (4, 5) else .04, .04]], "pick": 0, "hand": 0, "was": -1,
                "since": s - (0.1 if i == 4 else 0.3) if i % 2 == 0 else s - 0.2, "from": s - (0.8 if i % 2 == 0 else 0.2)}
               for i, s in enumerate(q.sorted_shots())]
    for i in range(8):
        review.mark(q, i, "C" if i in (4, 5) else "A")
    q.shooter.alpha, q.shooter.charlie, q.shooter.score = 6, 2, 36.0
    log.add_project(Project(tracks=[q], stage_name=str(n), mode=MODE_HUD))
log.save()
e = list(journal.Log(tmp / "log.json").entries.values())
g = journal.figures(e[0])
assert abs(g["on_small"] - 0.1) < 0.002 and abs(g["on_large"] - 0.3) < 0.002 and abs(g["on"] - 0.25) < 0.002, g
assert "on" in [r["key"] for r in journal.to_train(e)]
found = {r["key"]: r for r in journal.habits(e)["found"]}
print("over time", list(found))
assert found["small"]["share"] == 100 and found["small"]["other"] == 0 and "on" in found
assert journal.figures(journal.Entry(id="o", who="x", shots=[1, 2, 3]))["on"] is None

# --- the window
from ipsc.ui import aim_tab  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402

aim_tab.QMessageBox.warning = aim_tab.QMessageBox.information = lambda *a: (print("BOX", a[-1]), os._exit(3))


def until(done, what, secs=120):
    end = time.time() + secs
    while not done():
        assert time.time() < end, what
        app.processEvents()
        time.sleep(0.01)


m = MainWindow()
m.show_shot = lambda *a: None
m.project = Project(tracks=[fresh()], mode=MODE_HUD)
m.project.tracks[0].shooter.score = 30.0
m.open_analysis()
w = m.analysis
T = lambda: m.project.tracks[0]                       # noqa: E731
w.show()
assert not w.aimed.isHidden() and w.aimed.pic.isHidden() and w.aimed.b_measure.text().startswith("Measure aim"), "offered before it is measured"
w.aim.measure(spot)
until(lambda: not w.aim.worker, "measuring")
assert len(T().aimed) == 6 and T().aim_off and len(w.aim.rows) == 2
assert [w.aim.table.item(r, 5).text()[-2:] for r in (0, 1)] == [" s", " s"] and w.aim.table.item(0, 6).text().startswith("4.")
w._pick(2)
until(lambda: w.aimed.pic.pixmap() and not w.aimed.pic.pixmap().isNull(), "the picture")
assert "before the shot" in w.aimed.text.text()
w._pick(3)
assert "since the shot before" in w.aimed.text.text()
w._pick(2)
until(lambda: w.aimed.pic.img is not None, "the picture again")
was = aimed.of(T())[2]
w.aimed.b_none.click()
assert aimed.of(T())[2].why == "said" and aimed.taste().n == 1 and not w.aimed.known.isHidden()
until(lambda: not w.redoing, "the rest timed again")
assert all(q.held is not None for i, q in aimed.of(T()).items() if i != 2)
m.undo()
assert aimed.of(T())[2].size == was.size and aimed.taste().n == 0, "taken back, and what it taught with it"
until(lambda: w.aimed.pic.img is not None, "the picture after undo")
# clicking on the picture, where the target is
x, y, wide = w.aimed.pic.cut
c_ = aimed.of(T())[2].row["c"][aimed.of(T())[2].row["pick"]]


class Click:
    def position(self):
        return aim_tab.QPointF((c_[0] - x) / wide * w.aimed.pic.wide, (c_[1] - y) / wide * w.aimed.pic.wide)

    def button(self):
        return aim_tab.Qt.LeftButton


w.aimed.pic.mousePressEvent(Click())
until(lambda: not w.redoing, "timed again")
q = aimed.of(T())[2]
assert q.by_hand and abs(q.held - was.held) < 0.05 and abs(q.size - was.size) < 0.002, (q, was)
# a shot removed in the main window, with the analysis open
T().set_shots([s for s in T().shots if abs(s - shots[1]) > 0.01])
m.refresh()
assert len(aimed.of(T())) == 5 and w.aim.table.rowCount() >= 1
m.undo()
w.tabs.setCurrentIndex(w._tab(w.sl["aim_s"][0]))
assert w.aim_row[0].isRowVisible(w.aim_row[1])
T().aimed, T().aim_off = [], []
w.reload()
assert not w.aim_row[0].isRowVisible(w.aim_row[1]) and w.aimed.pic.isHidden()
T().camera = CAMERA_TOPDOWN
w.reload()
assert w.aimed.isHidden(), "nothing of this for a film from above"
print("the window")
os._exit(0)
