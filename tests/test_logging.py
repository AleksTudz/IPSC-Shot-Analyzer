"""Verbose logging: off by default, on from the Help menu, crashes always recorded."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from ipsc import applog

# keep this test out of the real log
tmp = Path(tempfile.mkdtemp(prefix="ipsc-log-"))
applog.log_dir = lambda: tmp
applog._handler = None

# --- off: the running commentary is not written, warnings still are -------
applog.setup(False)
applog.step("exporting", stage="One", frames=900)
applog.did("analysed", shots=12)
applog.warn("something odd")
for h in applog._log.handlers:
    h.flush()
text = applog.log_path().read_text(encoding="utf8")
assert "something odd" in text, "a warning must be recorded even with verbose off"
assert "analysed shots=12" in text, "how the major things went is always written"
assert "exporting" not in text, \
    "the running commentary must stay out until verbose is asked for"

# --- on: the commentary and its numbers are written -----------------------
applog.setup(True)
assert applog.is_on()
applog.step("exporting", stage="Two", frames=1234)
for h in applog._log.handlers:
    h.flush()
text = applog.log_path().read_text(encoding="utf8")
assert "exporting stage=Two frames=1234" in text, text[-400:]

# --- the environment report names what a bug report needs -----------------
env = applog.environment()
for want in ("IPSC Shot Analyzer", "python", "PySide6", "cv2", "ffmpeg", "log "):
    assert want in env, f"{want!r} missing from diagnostics:\n{env}"

# --- a crash is recorded whether or not verbose is on ---------------------
applog.setup(False)
try:
    raise ValueError("boom, for the test")
except ValueError:
    applog.exception("while doing something")
for h in applog._log.handlers:
    h.flush()
text = applog.log_path().read_text(encoding="utf8")
assert "boom, for the test" in text and "ValueError" in text, \
    "a crash must be in the log even with verbose off"

# --- the Help menu item drives it, and the choice is remembered -----------
from ipsc import settings as app_settings
st = app_settings.get()
assert hasattr(st, "verbose_log"), "the setting must exist so the choice survives a restart"
from ipsc.ui.main_window import MainWindow
src = __import__("inspect").getsource(MainWindow.set_verbose_log)
assert "st.save()" in src and "applog.setup" in src, \
    "toggling it must both save the choice and take effect now"
print("OK")
