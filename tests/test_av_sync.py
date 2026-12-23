"""The preview's sound must sit on its picture, measured rather than assumed."""
import os, subprocess, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from PySide6.QtGui import QGuiApplication
app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import audio_track
from ipsc.match import SUFFIX, Match
from ipsc.match_preview import Timeline
from ipsc.media import ffmpeg_exe
from ipsc.models import Project, Shooter, Track

F = ffmpeg_exe()
here = os.path.dirname(os.path.abspath(__file__))
root = tempfile.mkdtemp(prefix="ipsc-sync-")
R = audio_track.RATE

# A clip with one sharp click a known distance in, so a lag can be measured exactly.
CLICK_AT = 9.0
src = os.path.join(root, "bay.mp4")
subprocess.run([F, "-y", "-v", "error",
                "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25",
                "-f", "lavfi", "-i",
                f"sine=frequency=900:sample_rate=48000:duration=14,"
                f"volume='between(t,{CLICK_AT},{CLICK_AT + 0.05})':eval=frame",
                "-t", "14", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", src], check=True, capture_output=True)


def build(beep: float):
    """A one-stage match whose beep is `beep` seconds into the clip."""
    t = Track(video_path=src, shooter=Shooter("A", "B"))
    t.beep_time = beep
    t.set_shots([beep + 1.0, beep + 1.5, beep + 2.0])
    pr = Project(stage_name="S", tracks=[t])
    pr.export.preroll, pr.export.end_screen, pr.export.postroll = 1.0, 0.0, 1.0
    sp = os.path.join(root, f"s{beep:g}.ipsc.json")
    with open(sp, "w", encoding="utf-8") as f:
        f.write(pr.to_json())
    m = Match(name="M", base_dir=root)
    m.add_stage(sp)
    m.intro.enabled = False
    m.audio.path, m.audio.clips, m.audio.master = "", 1.0, 1.0
    p = os.path.join(root, f"m{beep:g}" + SUFFIX)
    m.save(p)
    m = Match.load(p)
    return m, Timeline(m)


def click_at(buf) -> float:
    """When the click lands in the mix, in seconds."""
    mono = np.abs(buf.astype(np.float32)).mean(axis=1)
    return float(np.argmax(mono)) / R


def expected(m, tl) -> float:
    """Where the picture puts that same moment."""
    from ipsc.overlay import Composer
    from ipsc.media import probe
    from ipsc.models import Project as P
    with open(tl.slots[0].entry.abs_path(m.base_dir), encoding="utf-8") as f:
        pr = P.from_json(f.read())
    comp = Composer(pr, [probe(src)])
    lo, _a, _h = comp.tau_range()
    # the click is at CLICK_AT in the clip; the part begins at src_time(0, lo)
    return tl.slots[0].start + (CLICK_AT - comp.src_time(0, lo))


# --- the beep well into the clip: the case that was broken ---------------
for beep in (2.0, 7.0, 11.0):
    m, tl = build(beep)
    buf = audio_track.build(m, tl)
    assert len(buf) > R, "the mix should not be empty"
    want = expected(m, tl)
    if not (0.2 < want < tl.total - 0.2):
        continue                      # the click falls outside this stage's window
    got = click_at(buf)
    assert abs(got - want) < 0.08, \
        f"beep at {beep}s: the sound is {got - want:+.2f}s out of step with the picture " \
        f"(heard at {got:.2f}s, picture puts it at {want:.2f}s)"

# --- and it is the beep that used to be ignored --------------------------
# Reading lo as a source time, as this once did, puts the click a whole beep_time out.
m, tl = build(11.0)
naive = tl.slots[0].start + (CLICK_AT - max(0.0, -1.0))
assert abs(click_at(audio_track.build(m, tl)) - naive) > 1.0, \
    "the old, wrong placement must not be what we now produce"

# --- a stage whose lead-in starts before the clip does --------------------
m, tl = build(0.3)              # 1 s of lead-in, only 0.3 s of clip before the beep
buf = audio_track.build(m, tl)
assert len(buf) > R
head = np.abs(buf[: int(0.5 * R)].astype(np.float32)).mean()
assert head < 200, f"the part before the clip starts should be silent, not wrapped ({head:.0f})"
print("OK")
