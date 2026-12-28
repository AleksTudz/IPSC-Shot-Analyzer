"""Right-clicking a shot in the main window: what the time before it was."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["XDG_DATA_HOME"] = os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
from ipsc import review  # noqa: E402
from ipsc.media import VideoInfo  # noqa: E402
from ipsc.models import MODE_HUD, Project, Shooter, Track  # noqa: E402
from ipsc.ui.analysis_window import TIME_COLORS  # noqa: E402
from ipsc.ui.main_window import MainWindow  # noqa: E402
import inspect  # noqa: E402

t = Track(video_path="x.mp4", shooter=Shooter("Anna", "Berg", alpha=6, charlie=2), beep_time=1.0)
t.set_shots([2.0, 2.3, 3.0, 3.2, 6.1, 6.4, 7.1, 7.3])
w = MainWindow()
w.project = Project(mode=MODE_HUD, tracks=[t])
v = {"path": "x.mp4", "width": 1280, "height": 720, "fps": 30.0, "duration": 9.0, "frames": 270}
w.infos = [VideoInfo(**{k: v.get(k, 0) for k in inspect.signature(VideoInfo).parameters})]
w.refresh()


def choose(i, k):
    next(a for a in w.before_menu(i).actions() if a.data() == k).trigger()


def lit(i):
    return "".join(a.data() for a in w.before_menu(i).actions() if a.isChecked())


def color(i):
    return w.table.item(i, 2).foreground().color().name()


assert [p.first for p in review.places(t)] == [0, 4] and lit(4) == "F" and color(4) == TIME_COLORS["move"]
assert lit(1) == "" and color(1) == TIME_COLORS["split"] and "as the app sees it" in w.table.item(1, 2).toolTip()
choose(1, "T")
assert lit(1) == "T" and color(1) == TIME_COLORS["transition"] and "as the app" not in w.table.item(1, 2).toolTip()
choose(1, "T")
assert lit(1) == "" and color(1) == TIME_COLORS["split"]
choose(2, "F")
assert [p.first for p in review.places(t)] == [0, 2, 4] and color(2) == TIME_COLORS["move"]
choose(2, "R")
assert lit(2) == "FR" and color(2) == TIME_COLORS["reload"]
w.undo()
w.undo()
t = w.project.tracks[0]
assert [p.first for p in review.places(t)] == [0, 4] and review.pauses(t) == {}
choose(4, "S")
assert [p.first for p in review.places(t)] == [0] and lit(4) == "S"
assert not any(a.isEnabled() for a in w.before_menu(0).actions() if a.data()), "nothing comes before the first shot"
print("OK")
os._exit(0)
