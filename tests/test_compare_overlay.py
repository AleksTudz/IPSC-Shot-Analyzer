"""The comparison on the video, with fields the user picks, and the analysis window that goes with it."""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PySide6.QtWidgets import QApplication, QComboBox

app = QApplication.instance() or QApplication([])
from test_compare import A, B  # noqa: E402
from ipsc import compare, overlay, review  # noqa: E402
from ipsc.media import VideoInfo  # noqa: E402
from ipsc.models import Project  # noqa: E402
from ipsc.theme import COMPARE_KINDS, Element, Theme, comparison_elements  # noqa: E402

frame = np.full((1080, 1920, 3), 90, np.uint8)
info = VideoInfo(path="", width=1920, height=1080, fps=30.0, frames=900)
overlay.Composer.alignment = lambda self: None              # there is no film here to line up


def shot(pr, tau):
    n = 2 if pr.mode == "sbs" else 1
    im = overlay.Composer(pr, [info] * n).compose(tau, [frame] * n)
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].copy()


def two(**kw):
    pr = Project(mode="sbs", tracks=[copy.deepcopy(A), copy.deepcopy(B)], **kw)
    pr.export.intro_marker = "none"
    return pr


# nothing of it is there from the start
pr = two()
assert not [e for e in pr.theme.elements if e.kind.startswith("cmp_")]
plain = {t: shot(pr, t) for t in (-0.5, 4.0, 11.0)}

# each of them draws, before, during and after, in both layouts
for layout in ("panels", "ghost"):
    base = two(layout=layout)
    empty = {t: shot(base, t) for t in (-0.5, 4.0, 11.0)}
    for el in comparison_elements():
        q = two(layout=layout)
        q.theme.elements.append(el)
        diff = [int((shot(q, t) != empty[t]).sum()) for t in (-0.5, 4.0, 11.0)]
        assert min(diff) > 3000, (layout, el.kind, diff)

# every field can be shown, and choosing changes the picture
el = next(e for e in comparison_elements() if e.kind == "cmp_fields")
pr.theme.elements.append(el)
seen = set()
for keys in (["cmp_first"], ["cmp_hf"], ["hit_factor", "alpha", "run_time"], list(compare.WHOLE)):
    el.params["slots"] = keys
    seen.add(shot(pr, 11.0).tobytes())
assert len(seen) == 4
el.params["slots"] = []
assert (shot(pr, 11.0) == plain[11.0]).all(), "no fields, no box"
pr.theme.elements.remove(el)
el = next(e for e in comparison_elements() if e.kind == "cmp_parts")
pr.theme.elements.append(el)
seen = set()
for kw in ({}, {"fields": list(compare.FIELDS)}, {"show": ["place"]}, {"gain": False}, {"total": False}, {"title": "X"}):
    el.params = {"w": 0.4, **kw}
    seen.add(shot(pr, 11.0).tobytes())
assert len(seen) == 6
for kw in ({"boxes": "dots"}, {"boxes": "none"}, {"rows": "current"}, {}):
    q = two()
    q.theme.elements.append(next(e for e in comparison_elements() if e.kind == "cmp_shots"))
    q.theme.elements[-1].params.update(kw)
    review.need(q.tracks[1], 0, 4)
    review.mark(q.tracks[0], 1, "C")
    seen.add(shot(q, 11.0).tobytes())
assert len(seen) == 10
one = Project(mode="hud", tracks=[copy.deepcopy(A)])
bare = shot(one, 6.0)
one.theme.elements.append(next(e for e in comparison_elements() if e.kind == "cmp_shots"))
assert (shot(one, 6.0) != bare).sum() > 3000, "shots by position work for one shooter too"

# reloads: nothing until one is marked, then the tile and the letter on the timeline
one = Project(mode="hud", tracks=[copy.deepcopy(A)])
shot(one, 7.2)                          # letters are drawn a hair differently the first time ever
bare = shot(one, 7.2)
one.theme.elements.append(Element("reload", 0.98, 0.4, align="right"))
assert (shot(one, 7.2) == bare).all()
review.set_pause(one.tracks[0], 4, "R")
assert (shot(one, 7.2) != bare).sum() > 3000
tile = shot(one, 7.2)
one.theme.elements[-1].params["stay"] = 0.1
assert (shot(one, 7.2) != tile).any(), "gone when its time is up"

# without anything to compare there is nothing, not an error
none = two()
none.tracks[1].beep_time = None
none.theme.elements += comparison_elements()
none.tracks[1].beep_time = 4.0
none.tracks[1].shots, none.tracks[1].trace, none.tracks[1].trace_full, none.tracks[1].trace_stops = [], [], [], []
shot(none, 4.0)

# saved and opened again, the choices are the same
el.params = {"w": 0.4, "fields": ["shots", "leave"], "show": ["place"]}
again = Theme.from_dict(pr.theme.to_dict())
assert next(e for e in again.elements if e.kind == "cmp_parts").params == el.params

# --- the editor: all of it at once, with what it replaces unticked and still there
from ipsc.ui.overlay_editor import OverlayEditor  # noqa: E402


class Reader:
    def frame_at(self, *_a, **_k):
        return frame


ed = OverlayEditor(two(), [Reader()] * 2, [info] * 2)
before = len(ed.theme.elements)
ed.add_comparison()
assert len(ed.theme.elements) == before + 5
assert not next(e for e in ed.theme.elements if e.kind == "splits_list").enabled
for e in list(ed.theme.elements):
    ed.select(e.id)                             # every settings page can be built
e = next(e for e in ed.theme.elements if e.kind == "cmp_fields")
ed.select(e.id)
n = len(e.params["slots"])
line = [c for c in ed.props_box.findChildren(QComboBox) if c.findData("cmp_pct") >= 0]
assert len(line) == n + 1
line[-1].setCurrentIndex(line[-1].findData("cmp_pct"))
assert e.params["slots"][-1] == "cmp_pct" and len(e.params["slots"]) == n + 1
app.processEvents()

# --- the analysis window
from ipsc.ui.analysis_window import AnalysisWindow  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402


class Main(QWidget):
    def __init__(self, project):
        super().__init__()
        self.project, self.infos, self.log, self.win = project, [info] * 2, [], None

    def n_tracks(self):
        return 2 if self.project.mode == "sbs" else 1

    def aligning(self):
        return False

    def begin_edit(self, label):
        self.log.append(label)

    def show_shot(self, i, t):
        self.log.append(("show", i, round(t, 2)))

    def refresh(self):
        self.win.reload()


m = Main(two(stage_name="Test"))
w = m.win = AnalysisWindow(m)
t = m.project.tracks[0]
w._pick(2)
assert m.log[-1] == ("show", 0, 13.3)
w._pick(0)
for k in "AACAAAAX":
    w._kind(k)
assert review.marks(t) == list("AACAAAAX") and "don't match" in w.agree.text() and not w.b_use.isHidden()
w.b_use.click()
assert (t.shooter.alpha, t.shooter.charlie) == (6, 1) and t.shooter.score == 33 and "match the result" in w.agree.text()
before = t.shooter.score, list(t.shots), copy.deepcopy(t.shot_marks)
w._pick(7)
w._what_never()
w._pick(2)
w._what_kind("A")
assert w.w.never == [7] and w.w.kinds[2] == "A" and float(w.hf_new.text()) > float(w.hf_real.text())
assert (t.shooter.score, t.shots, t.shot_marks) == before, "playing with it changed the real run"
w._what_try(w.idea_rows[0][1])
w._what_reset()
assert w.hf_new.text() == w.hf_real.text()
w.who.setCurrentIndex(1)
assert w.track is m.project.tracks[1] and w.parts.rowCount() > 5 and "faster" in w.verdict.text()
w._copy()
w.who.setCurrentIndex(0)
w._pick(4)
w._pause("R")
assert review.pauses(m.project.tracks[0]) == {4: "R"} and "Reloads" in w.maybe_lbl.text()
w._pause("R")
assert review.pauses(m.project.tracks[0]) == {}
# split and transition by their keys, and what the app says until then
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402


def press(key):
    w.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier))


w.tabs.setCurrentIndex(0)
w._pick(3)
assert "going by the time" in w.shot_lbl.text() and not w.b_pause["S"].isChecked()
was = w.strip.sorts[3]
other = {"split": ("T", Qt.Key_T, "transition"), "transition": ("S", Qt.Key_S, "split")}[was]
press(other[1])
assert review.pauses(m.project.tracks[0]) == {3: other[0]} and w.strip.sorts[3] == other[2]
assert w.b_pause[other[0]].isChecked() and "going by the time" not in w.shot_lbl.text() and w.sel == 3
press(other[1])
assert review.pauses(m.project.tracks[0]) == {} and w.strip.sorts[3] == was
# a movement is a new position, by the key, and a reload on the move is both
tr = m.project.tracks[0]
starts = [p.first for p in review.places(tr)]
i = next(q for q in range(1, len(tr.shots)) if q not in starts)
w._pick(i)
press(Qt.Key_F)
assert i in [p.first for p in review.places(tr)] and w.b_pause["F"].isChecked() and w.strip.sorts[i] == "move"
press(Qt.Key_R)
assert w.b_pause["F"].isChecked() and w.b_pause["R"].isChecked() and review.reloads(tr)[0]["moving"]
press(Qt.Key_T)
assert not w.b_pause["F"].isChecked() and w.b_pause["T"].isChecked() and w.strip.sorts[i] == "transition"
press(Qt.Key_F)
assert w.b_pause["F"].isChecked() and review.pauses(tr) == {}
press(Qt.Key_F)
assert [p.first for p in review.places(tr)] == starts and not w.b_pause["F"].isChecked()
w._pick(0)
press(Qt.Key_S)
assert review.pauses(m.project.tracks[0]) == {}, "nothing comes before the first shot"
from ipsc import overlay  # noqa: E402
from ipsc.theme import default_theme  # noqa: E402
sty = overlay.Style(default_theme(), {})
slow, fast = overlay.split_color(sty, 3, 2.0, 0.4), overlay.split_color(sty, 3, 0.2, 0.4)
assert slow == sty.col("transition") and overlay.split_color(sty, 3, 2.0, 0.4, "S") == sty.col("slow")
assert overlay.split_color(sty, 3, 2.0, 0.4, "R") == sty.col("reload") != sty.col("transition")
assert overlay.split_color(sty, 3, 2.0, 0.4, "F") == sty.col("move") and overlay.split_color(sty, 3, 2.0, 0.4, "RF") == sty.col("reload")
assert len({sty.col(k).name() for k in ("move", "reload", "transition", "slow", "normal", "fast", "draw")}) == 7
tr = copy.deepcopy(m.project.tracks[0])
i = next(q for q in range(1, len(tr.shots)) if q not in [p.first for p in review.places(tr)])
assert i not in overlay.before_shots(tr) and all(overlay.before_shots(tr)[p.first] == "F" for p in review.places(tr)[1:])
review.say_before(tr, i, "F")
assert overlay.before_shots(tr)[i] == "F"
review.say_before(tr, i, "R")
assert overlay.before_shots(tr)[i] == "RF"
review.say_before(tr, i, "T")
assert overlay.before_shots(tr)[i] == "T"
assert overlay.split_color(sty, 3, 0.2, 0.4, "T") == sty.col("transition") != fast == overlay.split_color(sty, 3, 0.2, 0.4, "S")
m.project = Project(mode="hud", tracks=[Project().tracks[0]])
w.reload()
assert not w.none.isHidden() and not w.tabs.isTabVisible(2)
print("compared on the video")
