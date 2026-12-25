"""Asking for the graphics card must never cost anybody their export."""
import os
import sys
import tempfile
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import imageio_ffmpeg  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

app = QGuiApplication.instance() or QGuiApplication([])
from ipsc import export, match_export, outputs  # noqa: E402
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    clip = os.path.join(d, "run.mp4")
    wr = imageio_ffmpeg.write_frames(clip, (640, 352), fps=30, quality=6)
    wr.send(None)
    for k in range(150):
        wr.send(np.full((352, 640, 3), 60 + k // 2, np.uint8))
    wr.close()

    def project():
        t = Track(video_path=clip, shooter=Shooter("A", "B"))
        t.beep_time, t.stop_time = 1.0, 3.0
        t.set_shots([1.5, 2.0, 2.5])
        return Project(tracks=[t])

    out = os.path.join(d, "out.mp4")
    plain = export.encode_args
    used = []
    export.encode_args = lambda *a: used.append("processor") or plain(*a)
    real = export.gpu_works

    def run(works, args=None, **kw):
        used.clear()
        export.GPU = True
        export.gpu_works = lambda *a: used.append("asked") or works
        keep = export.gpu_args
        if args:
            export.gpu_args = lambda *a: args
        try:
            export.export_video(project(), out, **kw)
        finally:
            export.gpu_args = keep
        return probe(out).duration

    base = run(False)
    assert base > 2 and "asked" in used
    # passes the check and then cannot do the job: a driver that gives up, a card with no room left
    assert abs(run(True, ["-c:v", "no_such_encoder"]) - base) < 0.1
    # and when it does work, its options are the ones that are used
    assert abs(run(True, ["-c:v", "mpeg4", "-q:v", "3"]) - base) < 0.1
    import cv2
    c = cv2.VideoCapture(out)
    code = int(c.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").decode()
    c.release()
    print("written by the card's options:", code)
    assert code.lower() in ("fmp4", "mp4v")
    run(True, allow_gpu=False)
    assert "asked" not in used, "a match must stay on one encoder"
    import inspect
    assert "allow_gpu=False" in inspect.getsource(match_export.render_stage)

    # the real check, on this machine: a plain yes or no, never an exception
    export.gpu_works = real
    ex = project().export
    for mode in (outputs.MODE_QUALITY, outputs.MODE_SIZE):
        ex.size_mode = mode
        assert export.gpu_works(export.gpu_args(ex, 640, 352, 30, 5, False), 640, 352) in (True, False)

    # cancelling stops all the threads and leaves nothing behind
    export.GPU = False
    n = threading.active_count()
    calls = []
    try:
        export.export_video(project(), out, cancel=lambda: calls.append(1) or len(calls) > 20)
        raise AssertionError("was not cancelled")
    except RuntimeError as e:
        assert "cancelled" in str(e)
    assert not os.path.exists(out) and threading.active_count() <= n
print("whatever the card does, the export is finished")
