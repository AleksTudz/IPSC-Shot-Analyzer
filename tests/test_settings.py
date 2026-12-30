"""App settings: defaults, save/load round trip, bad files, export defaults, and the Settings dialog."""
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["XDG_DATA_HOME"] = os.environ["APPDATA"] = str(tmp)   # keep the real app data out of it
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ipsc import settings as app_settings  # noqa: E402
from ipsc.models import Project  # noqa: E402
from ipsc.settings import AppSettings  # noqa: E402

# round trip
p = tmp / "s.json"
AppSettings(sensitivity=70, min_split_ms=120, sound_device="Speakers (WASAPI)", preroll=3.0, crf=22).save(p)
t = AppSettings.load(p)
assert (t.sensitivity, t.min_split_ms, t.sound_device, t.preroll, t.crf) == (70, 120, "Speakers (WASAPI)", 3.0, 22)

# missing / broken / odd files never stop the app
assert AppSettings.load(tmp / "nope.json") == AppSettings()
p.write_text("{not json")
assert AppSettings.load(p) == AppSettings()
p.write_text(json.dumps({"sensitivity": "80", "volume": "loud", "from_the_future": 1}))
s = AppSettings.load(p)
assert s.sensitivity == 80 and s.volume == 100
print("store OK")

# export defaults reach a project
pr = Project()
AppSettings(preroll=1.0, postroll=4.0, end_screen=3.0, max_height=720, crf=26,
            ghost_opacity=0.5).apply_export_defaults(pr.export)
e = pr.export
assert (e.preroll, e.postroll, e.end_screen, e.max_height, e.crf, e.ghost_opacity) == (1.0, 4.0, 3.0, 720, 26, 0.5)

# the dialog: change things, press OK, they're saved and used by a new stage
from PySide6.QtWidgets import QApplication  # noqa: E402
app = QApplication.instance() or QApplication([])
from ipsc.ui.settings_dialog import PAGES, SettingsDialog  # noqa: E402
from ipsc.ui.setup_dialog import SetupDialog  # noqa: E402

app_settings.set_current(None)
d = SettingsDialog(None)
assert d.stack.count() == len(PAGES)
d.sens.setValue(65)
d.split.setValue(110)
d.ask_timer.setChecked(False)
d.pre.setValue(4.0)
d.height.setCurrentIndex(d.height.findData(720))
d.like_last.setChecked(False)
assert d.quality_snd.currentData() is False          # standard playback unless chosen
d.quality_snd.setCurrentIndex(1)
d.accept()
from ipsc.folders import data_dir  # noqa: E402
saved = json.loads((data_dir() / "settings.json").read_text())
assert (saved["sensitivity"], saved["min_split_ms"], saved["ask_timer"], saved["preroll"], saved["max_height"]) == \
    (65, 110, False, 4.0, 720)
assert saved["hq_playback"] is True
app_settings.set_current(None)                   # as after a restart
assert app_settings.get().sensitivity == 65
sd = SetupDialog(None)
assert sd.project.export.preroll == 4.0 and sd.project.export.max_height == 720
# Cancel changes nothing
d = SettingsDialog(None, "Export")
assert d.stack.currentIndex() == PAGES.index("Export")
d.pre.setValue(9.0)
d.reject()
assert app_settings.get().preroll == 4.0
print("OK")
