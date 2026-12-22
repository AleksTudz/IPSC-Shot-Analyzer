"""An export either produces a file that plays, or no file at all."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import outputs
from ipsc.export import export_video, playable
from ipsc.models import Project, Shooter, Track

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "testdata", "shooter1.mp4")
root = tempfile.mkdtemp(prefix="ipsc-integrity-")


def stage(preset):
    sh = Shooter("Johan", "Andersson")
    sh.alpha, sh.charlie, sh.official_time = 3, 1, 2.4
    t = Track(video_path=src, shooter=sh)
    t.beep_time = 1.0
    t.set_shots([1.5, 2.0, 2.6, 3.2])
    pr = Project(mode="hud", stage_name="S", tracks=[t])
    pr.export.preroll, pr.export.end_screen = 0.3, 1.0
    p = next(x for x in outputs.PRESETS if x.key == preset)
    pr.export.preset, pr.export.max_height, pr.export.crf = p.key, p.height, p.crf
    pr.export.max_fps, pr.export.aspect, pr.export.size_mode = p.max_fps or 0, p.aspect, p.mode
    return pr


# --- a finished export plays ----------------------------------------------
for preset in ("youtube", "instagram", "web"):
    out = os.path.join(root, f"{preset}.mp4")
    export_video(stage(preset), out)
    playable(out)                      # raises if it would not open
    assert os.path.getsize(out) > 2000, preset

# --- a cancelled export leaves nothing behind -----------------------------
# A half-written mp4 has no moov atom and will not play at all. Leaving one looks exactly like
# "the export produced a broken file", which is worse than no file.
out = os.path.join(root, "cancelled.mp4")
calls = {"n": 0}


def cancel():
    calls["n"] += 1
    return calls["n"] > 3              # let a few frames through, then pull the plug


try:
    export_video(stage("youtube"), out, cancel=cancel)
    raise AssertionError("a cancelled export must raise")
except RuntimeError as e:
    assert "cancel" in str(e).lower(), str(e)
assert not os.path.exists(out), "a cancelled export must not leave a half-written file"

# --- a file that cannot be opened is reported, not handed over ------------
bad = os.path.join(root, "truncated.mp4")
with open(bad, "wb") as f:
    f.write(b"\x00" * 4096)            # the right size, none of the structure
try:
    playable(bad)
    raise AssertionError("a file that cannot be opened must be reported")
except RuntimeError as e:
    assert "not be opened" in str(e) or "no usable file" in str(e), str(e)

for empty in ("", os.path.join(root, "nothing.mp4")):
    try:
        playable(empty)
        raise AssertionError("a missing file must be reported")
    except RuntimeError:
        pass
print("OK")
