"""Transitions in three parts: against a drawn film where the moments are known, and in the project, log and window."""
import os
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ipsc import aim, journal, review  # noqa: E402
from ipsc.media import ffmpeg_exe  # noqa: E402
from ipsc.models import CAMERA_TOPDOWN, MODE_HUD, Project, Shooter, Track  # noqa: E402

tmp = tempfile.mkdtemp()
W, H = 640, 360


# --- a drawn film: a wall seen by a turning head, and a gun that goes its own way on it
def wall():
    rng = np.random.default_rng(3)
    big = cv2.resize(rng.integers(40, 170, (70, 200, 3), np.uint8), (2000, 700), interpolation=cv2.INTER_CUBIC)
    for _ in range(260):
        x, y = int(rng.integers(0, 2000)), int(rng.integers(0, 700))
        c = tuple(int(v) for v in rng.integers(20, 230, 3))
        cv2.rectangle(big, (x, y), (x + int(rng.integers(6, 60)), y + int(rng.integers(6, 60))), c, -1 if rng.random() < .5 else 2)
    return big


def ease(t, a, b):
    k = np.clip((t - a) / (b - a), 0, 1)
    return k * k * (3 - 2 * k)


def film(path, fps, shots, aims, late=0.0):
    """aims: [(place on the wall, leaves, arrives)], the first with None. late: the sound comes this much later."""
    p = subprocess.Popen([ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
                          "-i", "-", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    big, rng = wall(), np.random.default_rng(5)
    for i in range(int((shots[-1] + 0.8) * fps)):
        t = i / fps
        g, look = float(aims[0][0]), float(aims[0][0])
        for (x0, *_), (x1, u, v) in zip(aims, aims[1:]):
            g += (x1 - x0) * ease(t, u, v)
            look += (x1 - x0) * ease(t, u - 0.08, v - 0.10)         # the eyes go first
        sway = 5 * np.sin(2.1 * t)
        left = look - W / 2 + sway
        m = np.float32([[1, 0, -left], [0, 1, -150 - 3 * np.sin(1.3 * t)]])
        img = cv2.warpAffine(big, m, (W, H), flags=cv2.INTER_LINEAR)
        gx, gy = g - left, 215.0
        since = min([t - (s - late) for s in shots if t >= s - late] or [9])
        up = 16 * np.exp(-since / 0.045) if since < 0.3 else 0.0
        gy -= up
        c = (int(round(gx * 16)), int(round(gy * 16)))
        S = lambda x, y: (c[0] + int(x * 16), c[1] + int(y * 16))      # noqa: E731
        k = dict(lineType=cv2.LINE_AA, shift=4)
        cv2.fillPoly(img, [np.array([S(-14, 40), S(14, 40), S(90, 200), S(-90, 200)], np.int32)], (45, 40, 38), **k)
        cv2.ellipse(img, S(0, 34), (24 * 16, 26 * 16), 0, 0, 360, (130, 160, 215), -1, **k)
        cv2.rectangle(img, S(-9, -4), S(9, 34), (28, 26, 26), -1, **k)
        cv2.rectangle(img, S(-13, -26), S(13, -3), (20, 20, 20), 3, **k)
        if since < 1.0 / fps:
            cv2.circle(img, S(0, -34), 22 * 16, (120, 220, 255), -1, **k)
        noise = rng.normal(0, 3, img.shape)
        p.stdin.write(np.clip(img + noise, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    assert p.wait() == 0


shots = [1.0, 1.25, 1.95, 2.18, 3.0, 3.22, 3.9, 4.12]
pairs = [(1, 2), (3, 4), (5, 6), (6, 7)]
aims = [(700, None, None), (930, 1.36, 1.66), (640, 2.38, 2.76), (760, 3.30, 3.52)]


def truth(i):
    """When the drawn gun is off the first target and near the next: as far from it as the measuring allows."""
    (x0, *_), (x1, u, v) = aims[i], aims[i + 1]
    way = abs(x1 - x0) / W
    near = float(np.clip(aim.NEAR * way, 0.010, 0.020)) / way
    q = np.linspace(u, v, 5000)
    k = ease(q, u, v)
    a, b = shots[pairs[i][0]], shots[pairs[i][1]]
    return q[k > near][0] - a, b - q[k < 1 - near][-1]


for fps, late in ((30, 0.04), (60, 0.0)):
    f = os.path.join(tmp, f"a{fps}.mp4")
    film(f, fps, shots, aims, late)
    d = {}
    got = aim.measure(f, shots, pairs, at=(shots[0], 0.5, 0.33), detail=d)
    print(fps, late, "lag", round(d.get("lag", 9), 3),
          [(round(p.leave, 2), round(p.move, 2), round(p.hold, 2), p.why) for p in got])
    assert abs(d["lag"] - late) < 0.6 / fps + 0.005, d["lag"]
    assert [p.why for p in got] == ["", "", "", "still"], [p.why for p in got]
    slack = 0.012 + 1.0 / fps
    for n, p in enumerate(got[:3]):
        a, c = truth(n)
        # the drawn film is late: the shot is heard after it is seen, and the moments go by what is seen
        assert abs(p.leave - a - late) < slack and abs(p.hold - c + late) < slack, (p, a, c)
        assert abs(p.leave + p.move + p.hold - (p.b - p.a)) < 0.005
wrong = aim.measure(f, shots, pairs, at=(shots[0], 0.12, 0.10))
print("pointed at the wall:", [p.why or "measured" for p in wrong])
assert not any(p.ok for p in wrong), "the wall is no gun"
stopped = aim.measure(f, shots, pairs, at=(1.0, .5, .33), cancel=lambda: True)
assert stopped == []
print("a drawn film")

# --- the moments from a path
fps = 60
t = np.arange(0, 1.2, 1 / fps)
x = 0.4 + 0.3 * ease(t, 0.35, 0.65)
y = np.full_like(t, 0.3)
p = aim.split_up(t, x, y, 0.2, 1.0, fps)
assert p.ok and abs(p.leave - 0.17) < 0.03 and abs(p.hold - 0.38) < 0.04, p
rec = y - 0.03 * np.exp(-np.clip(t - 0.2, 0, None) / 0.04) * (t >= 0.2)
assert abs(aim.split_up(t, x, rec, 0.2, 1.0, fps).leave - p.leave) < 0.01, "recoil is not leaving"
high = y - 0.05 * (1 - ease(t, 0.65, 0.85))              # across in time, but still coming down
assert aim.split_up(t, x, high, 0.2, 1.0, fps).hold < p.hold - 0.1, "above the target is not on it"
over = x + 0.05 * np.exp(-((t - 0.68) / 0.04) ** 2)
assert aim.split_up(t, over, y, 0.2, 1.0, fps).hold < p.hold - 0.03, "swung too far: it counts from where it stays"
assert aim.split_up(t, np.full_like(t, .4), y, 0.2, 1.0, fps).why == "still"
hole = x.copy()
hole[(t > 0.4) & (t < 0.6)] = np.nan
assert aim.split_up(t, hole, y, 0.2, 1.0, fps).why == "sight"
low = np.where((t > 0.34) & (t < 0.66), 0.95, 0.6)
q = aim.split_up(t, hole, y, 0.2, 1.0, fps, low)
assert q.ok and abs(q.leave - p.leave) < 0.02, "lowered out of the picture on the way: both moments were seen"
hole[(t > 0.3) & (t < 0.6)] = np.nan
assert aim.split_up(t, hole, y, 0.2, 1.0, fps, low).why == "sight", "it left while out of sight"
assert aim.split_up(t, 0.4 + 0.06 * np.clip(t - 0.2, 0, 0.8) / 0.8, y, 0.2, 1.0, fps).why in ("drift", "rest")
print("the moments")


# --- in the project
def run(name="Anna", hold=0.3, bad=False):
    t = Track(video_path="x.mp4", shooter=Shooter(name, "Berg", alpha=9, charlie=1), beep_time=1.0)
    t.set_shots([2.0, 2.2, 2.9, 3.1, 3.8, 4.0, 4.7, 4.9, 5.6, 5.8])
    t.place_by_hand = True
    for i in (2, 4, 6, 8):
        review.set_pause(t, i, "T")
    return t


t = run()
assert aim.wanted(t) == [(1, 2), (3, 4), (5, 6), (7, 8)] and aim.of(t) == {}
s = t.sorted_shots()
aim.keep(t, [aim.Phases(s[i], s[j], 0.1, 0.3, 0.3, 0.2) for i, j in aim.wanted(t)[:3]] + [aim.Phases(s[7], s[8], why="sight")])
got = aim.of(t)
assert list(got) == [2, 4, 6, 8] and got[8].why == "sight" and abs(got[2].leave - 0.1) < 1e-6
back = Project.from_json(Project(tracks=[t]).to_json()).tracks[0]
assert aim.of(back) == got
t.set_shots([2.0, 2.2, 2.95, 3.1, 3.8, 4.0, 4.7, 4.9, 5.6, 5.8])
assert abs(aim.of(t)[2].hold - 0.35) < 1e-6 and abs(aim.of(t)[2].leave - 0.1) < 1e-6, "a shot moved: the moments stay in the film"
aim.by_hand(t, 8, 5.0, 5.4)
assert aim.of(t)[8].ok and aim.of(t)[8].by_hand and abs(aim.of(t)[8].move - 0.4) < 1e-6
s = t.sorted_shots()
aim.keep(t, [aim.Phases(s[7], s[8], 0.2, 0.2, 0.3, 0.2)])
assert aim.of(t)[8].by_hand and len(aim.of(t)) == 1, "measuring again leaves what was put right by hand"
review.set_pause(t, 8, "R")
assert aim.of(t) == {}, "it was a reload: no transition"
P = lambda *v: aim.Phases(0, sum(v), *v, way=.2)      # noqa: E731
assert aim.to_win([P(.1, .2, .3)] * 3) == {}, "too few to say anything"
win = aim.to_win([P(.1, .2, .2), P(.1, .2, .2), P(.1, .2, .2), P(.1, .2, .6)])
assert max(win, key=win.get) == "hold" and abs(win["hold"] - 0.4) < 1e-9
far = aim.to_win([aim.Phases(0, 1, .1, .2, .2, .1)] * 3 + [aim.Phases(0, 1, .1, .4, .2, .4)])
assert far["move"] < 1e-9, "four times as far may take twice as long"
print("in the project")

# --- over time
log = journal.Log(journal.Path(tmp) / "log.json")
for n in range(8):
    q = run()
    q.video_path = f"{n}.mp4"
    s = q.sorted_shots()
    aim.keep(q, [aim.Phases(s[i], s[j], 0.1, 0.3, 0.1 if k % 2 else 0.3, 0.2) for k, (i, j) in enumerate(aim.wanted(q))])
    for i in range(10):
        review.mark(q, i, "C" if i in (4, 8) else "A")
    q.shooter.alpha, q.shooter.charlie = 8, 2
    q.shooter.score = 46.0
    log.add_project(Project(tracks=[q], stage_name=str(n), mode=MODE_HUD))
log.save()
again = journal.Log(journal.Path(tmp) / "log.json")
e = list(again.entries.values())
assert len(e) == 8 and all(len(x.aim) == 4 for x in e)
f = journal.figures(e[0])
assert abs(f["aim_leave"] - 0.1) < 1e-6 and abs(f["aim_hold"] - 0.2) < 1e-6
keys = {r["key"]: r for r in journal.to_train(e)}
assert "aim_leave" in keys and "aim_hold" in keys
old = journal.Entry(id="o", who="x", shots=[1, 2, 3])
assert journal.figures(old)["aim_leave"] is None, "nothing measured"
h = journal.habits(e)
print("over time:", [r["key"] for r in h["found"]], h["enough"])
assert h["enough"] and "hold" in [r["key"] for r in h["found"]]

# --- the window
from ipsc.ui import aim_tab  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402


aim_tab.QMessageBox.warning = aim_tab.QMessageBox.information = lambda *a: (print("BOX", a[-1]), os._exit(3))
m = MainWindow()
m.show_shot = lambda *a: None               # no film loaded in the main window here
f = os.path.join(tmp, "a60.mp4")
t = Track(video_path=f, shooter=Shooter("Anna", "Berg", alpha=8), beep_time=0.3)
t.set_shots(shots)
t.place_by_hand = True
for i in (2, 4, 6):
    review.set_pause(t, i, "T")
m.project = Project(tracks=[t], mode=MODE_HUD)
m.open_analysis()
tab = m.analysis.aim
assert m.analysis._tab(tab) == 1 and tab.go.isEnabled() and not tab.rows
d = aim_tab.PointOut(t)
assert d.img is not None and not d.ok.isEnabled()


class At:
    def position(self):
        return aim_tab.QPointF(0.5 * d.WIDE, 0.33 * d.WIDE)


d._click(At())
assert d.ok.isEnabled() and d.value() == [1.0, 0.5, 0.33]
d.go(1)
assert not d.ok.isEnabled(), "another picture, point it out again"
tab.measure([1.0, 0.5, 0.33])
import time  # noqa: E402

end = time.time() + 180
while tab.worker and time.time() < end:
    app.processEvents()
    time.sleep(0.01)
assert tab.worker is None and len(tab.rows) == 3 and all(p.ok for _, p in tab.rows), tab.summary.text()
assert t.gun_spot == [1.0, 0.5, 0.33]
m.analysis.tabs.setCurrentIndex(1)
m.analysis.show()
tab.table.selectRow(1)
end = time.time() + 20
while time.time() < end and any(p.pixmap().isNull() for _, p in tab.pics):
    app.processEvents()
    time.sleep(0.01)
assert not any(p.pixmap().isNull() for _, p in tab.pics), "the pictures of the two moments"
tab.one.moved.emit(0.15, 0.5)
assert aim.of(t)[4].by_hand and abs(aim.of(t)[4].leave - 0.15) < 1e-6
m.undo()
assert not aim.of(m.project.tracks[0])[4].by_hand
if len(sys.argv) > 1:
    m.analysis.grab().save(sys.argv[1])
m.project.tracks[0].camera = CAMERA_TOPDOWN
m.analysis.reload()
assert not tab.go.isEnabled() and not tab.rows and "head camera" in tab.summary.text()
m.project.tracks[0].camera = ""
m.project.tracks[0].set_shots([1.0])
m.analysis.reload()
assert not tab.go.isEnabled()
print("the window")
os._exit(0)
