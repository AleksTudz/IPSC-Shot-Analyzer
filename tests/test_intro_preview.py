"""The Intro tab plays the chosen effect on the user's own clip."""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.ui.export_dialog import ExportDialog  # noqa: E402

d = tempfile.mkdtemp()
clip = os.path.join(d, "run.mp4")
wr = imageio_ffmpeg.write_frames(clip, (640, 352), fps=30, quality=6)
wr.send(None)
for _ in range(240):
    wr.send(np.full((352, 640, 3), 90, np.uint8))
wr.close()
t = Track(video_path=clip, shooter=Shooter("A", "B"))
t.beep_time, t.stop_time, t.trace_size = 3.0, 6.0, 0.15
t.trace = [(k / 10, 0.5, 0.5) for k in range(80)]
t.set_shots([4.0, 5.0])
pr = Project(mode="topdown", tracks=[t])
dlg = ExportDialog(pr, [probe(clip)])
dlg.show()


def wait(until, secs=10):
    end = time.time() + secs
    while time.time() < end and not until():
        app.processEvents()
        time.sleep(0.01)
    return until()


assert not dlg._intro_timer.isActive(), "nothing plays while another tab is open"
dlg.tabs.setCurrentWidget(dlg.intro_tab)
assert wait(lambda: not dlg.intro_view.pixmap().isNull()), "no preview appeared"


def shown(effect, at=0.5):
    dlg.marker_eff.setCurrentIndex(dlg.marker_eff.findData(effect))
    dlg._intro_timer.stop()
    dlg._clock = type("C", (), {"elapsed": lambda self: at * 1000, "start": lambda self: None})()
    dlg._intro_frame()
    q = dlg.intro_view.pixmap().toImage().convertToFormat(dlg.intro_view.pixmap().toImage().Format.Format_RGB32)
    return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.width(), 4)[:, :, :3].astype(int).copy()


a, b, c = shown("lock"), shown("crosshair"), shown("none")
print("changed pixels: lock against none", int((np.abs(a - c).max(2) > 40).sum()),
      " crosshair against lock", int((np.abs(a - b).max(2) > 40).sum()))
assert (np.abs(a - c).max(2) > 40).sum() > 60 and (np.abs(a - b).max(2) > 40).sum() > 60
dlg.intro_ms.setValue(5000)                       # longer than what was read: more is fetched
assert wait(lambda: len(dlg._opening[0]) / 20 > 4.5)
dlg.reject()
assert dlg._loader.isFinished() and not dlg._intro_timer.isActive()
assert pr.export.intro_ms != 5000, "cancelling changes nothing in the stage"
print("each effect can be seen before it is exported")
