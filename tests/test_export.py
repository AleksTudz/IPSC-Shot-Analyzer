import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QGuiApplication  # noqa: E402

from ipsc.detect import detect_beep, detect_shots, track_shooter  # noqa: E402
from ipsc.export import export_video  # noqa: E402
from ipsc.media import ffmpeg_exe, load_audio  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402

app = QGuiApplication([])
d = Path(__file__).resolve().parent / "testdata"
out = d / "out"
out.mkdir(exist_ok=True)


def analysed(path, shooter, start_xy):
    a = load_audio(str(path))
    b = detect_beep(a).time
    t = Track(video_path=str(path), shooter=shooter, beep_time=b)
    t.set_shots(detect_shots(a, b))
    x, y = start_xy
    t.trace = track_shooter(str(path), b, t.sorted_shots()[-1] + 0.5, (x - 0.03, y - 0.05, 0.06, 0.1))
    return t


s1 = Shooter("Johan", "Andersson", "J. Andersson", "Stockholms PK", "Production Optics", 88, 14, 4, 1, 1, 0)
s2 = Shooter("Erik", "Lindqvist", "E. Lindqvist", "Göteborgs SK", "Standard", 92, 16, 3, 1, 0, 1)
t1 = analysed(d / "shooter1.mp4", s1, (200 / 1280, 500 / 720))
t2 = analysed(d / "shooter2.mp4", s2, (200 / 1280, 524 / 720))

modes = sys.argv[1:] or ["hud", "topdown", "sbs-panels", "sbs-ghost"]
for m in modes:
    mode, _, layout = m.partition("-")
    pr = Project(mode=mode, layout=layout or "panels", stage_name="Stage 3 – Test", tracks=[t1, t2])
    pr.export.preroll = 1.0
    pr.export.end_screen = 3.0
    f = out / f"{m}.mp4"
    export_video(pr, str(f))
    for ts in (0.8, 2.6, 7.4, 9.9):
        subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-ss", str(ts), "-i", str(f), "-frames:v", "1",
                        str(out / f"{m}_{ts}.jpg")], check=True)
    print("exported", f)
