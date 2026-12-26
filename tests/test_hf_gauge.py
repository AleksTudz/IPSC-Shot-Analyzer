"""The hit factor gauge: ends on exactly the entered hit factor, adapts its scale, and is off until ticked."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication

from ipsc import hitfactor, overlay, scoring
from ipsc.media import VideoInfo
from ipsc.models import Project, Shooter, Track
from ipsc.ssi_public import PublicRow, best_hit_factor
from ipsc.theme import GAUGE_SHOWS, GAUGE_STYLES, Theme

app = QApplication.instance() or QApplication([])


def run(n=22, every=0.45, **hits):
    s = Shooter(**hits)
    if "score" not in hits:
        s.score = scoring.ipsc_points(s)
    t = Track(shooter=s, beep_time=2.0)
    t.set_shots([2.0 + 1.2 + i * every for i in range(n)])
    return t


# --- whatever is entered, the hits add up and the last shot gives the real hit factor
rnd = random.Random(4)
for _ in range(400):
    n = rnd.randint(1, 40)
    t = run(n, alpha=rnd.randint(0, 30), charlie=rnd.randint(0, 8), delta=rnd.randint(0, 5), mike=rnd.randint(0, 3),
            no_shoot=rnd.randint(0, 2), procedurals=rnd.randint(0, 2), power_factor=rnd.choice(["Major", "Minor"]),
            official_time=rnd.choice([0.0, 14.37]))
    pts = hitfactor.spread(t.shooter, n)
    assert len(pts) == n and abs(sum(pts) - max(0, t.shooter.score)) < 1e-6, (sum(pts), t.shooter)
    r = hitfactor.Run(t)
    assert abs(r.at(r.end) - t.hit_factor()) < 1e-9
    assert abs(r.at(r.end - 1e-6) * r.end * r.k - (r.points[-2] if n > 1 and r.points[-2] > 0 else 0)) < 0.01
    assert abs(r.at(99) - t.hit_factor()) < 1e-9 and abs(r.smooth(99) - t.hit_factor()) < 1e-9
    assert r.at(-1) == r.at(0) == 0 and all(r.at(x / 20) >= 0 for x in range(400))

t = run(alpha=16, charlie=4, delta=1, mike=1)
r = hitfactor.Run(t)
pts = hitfactor.spread(t.shooter, 22)
assert sorted(pts) == sorted([5.0] * 16 + [3.0] * 4 + [1.0] + [-10.0]), pts
assert 4 < pts.index(-10.0) < 20, "a penalty comes during the run"
assert r.at(r.shots[4]) > r.at(r.shots[4] + 0.4), "falls while nothing is hit"
assert hitfactor.spread(run(24, alpha=22).shooter, 24).count(0.0) == 2, "make-up shots bring nothing"

# --- the pace: up at every hit, down while moving, its mean is the hit factor, and it settles there
q = run(alpha=15, charlie=3, n=18, official_time=11.3)
q.set_shots([2.0 + x for x in (2.08, 2.37, 2.55, 3.16, 4.06, 4.24, 4.47, 4.98, 5.19, 5.45, 7.55, 8.01, 8.37, 9.11,
                               9.31, 9.92, 10.3, 10.49)])
pace = hitfactor.Pace(q)
assert pace.smooth(1.0) == 0 and all(pace.smooth(x + 0.17) > pace.smooth(x) for x in pace.shots)
assert pace.smooth(7.5) < 0.3 * pace.smooth(5.6), "it sinks on the way to the next position"
assert abs(pace.smooth(pace.end + 1) - q.hit_factor()) < 1e-9
mean = sum(pace.raw(i / 200) for i in range(200 * 25)) / 200 / pace.end
assert abs(mean / q.hit_factor() - 1) < 0.01, (mean, q.hit_factor())
top = hitfactor.scale([pace])[0]
assert top >= max(pace.smooth(i / 50) for i in range(700)) * 0.97 and top > hitfactor.scale([hitfactor.Run(q)])[0]
early = run(alpha=1, n=1)
early.set_shots([2.3])
assert hitfactor.Run(early).at(0.29) == 0 and hitfactor.Pace(early).smooth(0.4) < 5, "one early hit is no 17"

# --- the scale follows the stage
for k in (0.3, 1, 3):
    q = run(alpha=22, official_time=10.0 / k)
    top, step, ref = hitfactor.scale([hitfactor.Run(q)])
    assert top > q.hit_factor() and 3 <= top / step <= 8, (top, step)
top0 = hitfactor.scale([r])[0]
t.shooter.stage_best_hf = 3 * r.final
assert hitfactor.scale([r])[0] > top0 and hitfactor.measure([r]) == 3 * r.final, "the winner sets it"
t.shooter.stage_best_hf = 0.0
rows = [PublicRow(first_name=a, last_name="X", division=b, hit_factor=c) for a, b, c in
        (("A", "Optics", 7.0), ("B", "Optics", 9.5), ("C", "Open", 12.0))]
assert best_hit_factor(rows, rows[0]) == 9.5

# --- off as standard, and added once, still off, to layouts from before
pr = Project(tracks=[t])
g = next(e for e in pr.theme.elements if e.kind == "hf_gauge")
assert not g.enabled
old = pr.theme.to_dict()
old["elements"] = [e for e in old["elements"] if e["kind"] != "hf_gauge"]
again = Theme.from_dict(dict(old, layout_version=2))
assert [e.enabled for e in again.elements if e.kind == "hf_gauge"] == [False]
assert not [e for e in Theme.from_dict(again.to_dict() | {"elements": old["elements"]}).elements if e.kind == "hf_gauge"]

# --- every style draws, in one picture and two, and draws nothing where there is nothing to say
frame = np.full((1080, 1920, 3), 90, np.uint8)
info = VideoInfo(path="", width=1920, height=1080, fps=30.0, frames=600)


def shot(pr, tau):
    n = 2 if pr.mode == "sbs" else 1
    im = overlay.Composer(pr, [info] * n).compose(tau, [frame] * n)
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].copy()


def differs(pr, tau):
    els = [e for e in pr.theme.elements if e.kind == "hf_gauge"]
    pics = []
    for on in (False, True):
        for e in els:
            e.enabled = on
        pics.append(shot(pr, tau))
    return int((pics[0] != pics[1]).sum())


seen = set()
assert "shows" not in g.params, "the average is the standard"
for shows in GAUGE_SHOWS:
    for style in GAUGE_STYLES:
        g.params.update(style=style, shows=shows)
        assert all(differs(pr, tau) > 1000 for tau in (-0.5, 5.0, r.end + 0.1))
        seen.add(shot(pr, 5.0).tobytes())
assert len(seen) == len(GAUGE_STYLES) * len(GAUGE_SHOWS), "two look the same"
two = Project(mode="sbs", layout="panels", tracks=[t, run(alpha=20, charlie=2)])
next(e for e in two.theme.elements if e.kind == "hf_gauge").enabled = True
assert differs(two, 5.0) > 1000
empty = Project(tracks=[run(alpha=0)])
assert differs(empty, 5.0) == 0, "drawn without hits"
pr.sport = "IDPA"
assert differs(pr, 5.0) == 0, "drawn in a sport without hit factor"

# --- and the editor offers the styles
from ipsc.ui.overlay_editor import OverlayEditor  # noqa: E402
pr.sport = Project().sport


class Reader:
    def frame_at(self, *_a, **_k):
        return frame

    read = get = frame_at


ed = OverlayEditor(pr, [Reader()], [info])
ed.select(next(e.id for e in ed.theme.elements if e.kind == "hf_gauge"))
from PySide6.QtWidgets import QComboBox  # noqa: E402
assert any(c.findData("graph") >= 0 for c in ed.props_box.findChildren(QComboBox))
print("the hit factor gauge")
