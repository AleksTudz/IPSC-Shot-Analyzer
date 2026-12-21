"""Output size and resolution: presets, the quality/target-size maths, and real encodes."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QGuiApplication  # noqa: E402

from ipsc import outputs as o  # noqa: E402
from ipsc.export import encode_args, export_video  # noqa: E402
from ipsc.media import probe  # noqa: E402
from ipsc.models import Project, Shooter, Track  # noqa: E402
from ipsc.overlay import Composer  # noqa: E402

app = QGuiApplication([])
d = Path(__file__).resolve().parent / "testdata"
out = d / "out"
out.mkdir(exist_ok=True)

# ---- presets round-trip to settings and back -------------------------------------------------
for p in o.PRESETS:
    if p.key == o.CUSTOM:
        continue
    assert o.match(p.height, p.mode, p.crf, p.target_mb, p.max_fps) == p.key, p.key
assert o.match(999, o.MODE_QUALITY, 18, 24.0, 0) == o.CUSTOM
assert o.by_key("nonsense").key == o.CUSTOM
print("presets round-trip:", ", ".join(p.key for p in o.PRESETS))

# ---- target size -> bitrate ------------------------------------------------------------------
kbps = o.size_to_video_kbps(24.0, 20.0, 128)
total_bytes = (kbps + 128) * 1000 * 20.0 / 8
assert 0.9 < total_bytes / (24 * o.MIB) <= 1.0, total_bytes / o.MIB
assert o.size_to_video_kbps(1.0, 600.0, 192) >= 150        # never a silly-low bitrate
# longer video, same target -> lower bitrate
assert o.size_to_video_kbps(24.0, 60.0, 128) < o.size_to_video_kbps(24.0, 20.0, 128)
print(f"24 MB over 20 s -> {kbps} kbps video")

# ---- quality estimate behaves sensibly -------------------------------------------------------
base = o.quality_kbps(18, 1920, 1080, 30)
assert o.quality_kbps(14, 1920, 1080, 30) > base > o.quality_kbps(28, 1920, 1080, 30)
assert o.quality_kbps(18, 1280, 720, 30) < base
assert base <= o.quality_cap_kbps(1080, 30)
# a soft, low-bitrate source is not estimated as needing a huge file
assert o.quality_kbps(18, 1920, 1080, 30, src_kbps=2000, src_pixels=1920 * 1080) < base / 2
print(f"quality estimate 1080p30: crf14 {o.quality_kbps(14,1920,1080,30):.0f} / "
      f"crf18 {base:.0f} / crf28 {o.quality_kbps(28,1920,1080,30):.0f} kbps")

lo, hi = o.estimate_range(o.MODE_SIZE, 18, 24.0, 1920, 1080, 30, 20, True)
assert hi == 24 * o.MIB and lo < hi
assert "24 MB" in o.describe_size(o.MODE_SIZE, lo, hi)
lo, hi = o.estimate_range(o.MODE_QUALITY, 18, 0, 1920, 1080, 30, 20, True)
assert lo < hi and "–" in o.describe_size(o.MODE_QUALITY, lo, hi)

# ---- encoder arguments -----------------------------------------------------------------------
pr = Project(mode="hud", tracks=[Track(video_path=str(d / "hud60.mp4"), shooter=Shooter("Test", "Shooter"))])
ex = pr.export
ex.size_mode, ex.crf = o.MODE_QUALITY, 23
a = encode_args(ex, 1920, 1080, 30, 20, True)
assert "-crf" in a and a[a.index("-crf") + 1] == "23" and "-b:v" not in a
ex.size_mode, ex.target_mb = o.MODE_SIZE, 10.0
a = encode_args(ex, 1280, 720, 30, 20, True)
assert "-b:v" in a and "-crf" not in a and "medium" in a
assert o.audio_kbps_for(o.MODE_SIZE) < o.audio_kbps_for(o.MODE_QUALITY)
print("encoder arguments: quality -> crf, target size -> average bitrate")

# ---- resolution, including "same as source" --------------------------------------------------
info = probe(str(d / "hud60.mp4"))
ex.size_mode, ex.crf = o.MODE_QUALITY, 20
for height, want in ((0, info.height), (480, 480), (2160, info.height)):   # never enlarged
    ex.max_height = height
    c = Composer(pr, [info])
    assert c.H == want, f"height {height}: got {c.H}, wanted {want}"
    assert c.W % 2 == 0 and c.H % 2 == 0
print(f"resolution: source {info.width}x{info.height} -> 'same as source' keeps it, 480p downscales, "
      "4K does not enlarge")

# ---- real encodes ----------------------------------------------------------------------------
pr.tracks[0].beep_time = 1.0
pr.tracks[0].set_shots([1.5 + 0.3 * k for k in range(8)])
pr.export.end_screen = 2.0

ex.max_height, ex.size_mode, ex.target_mb, ex.max_fps = 480, o.MODE_SIZE, 3.0, 0
f1 = str(out / "size_3mb.mp4")
export_video(pr, f1)
mb = os.path.getsize(f1) / o.MIB
assert mb <= 3.0 * 1.05, f"target 3 MB but got {mb:.2f} MB"
assert probe(f1).height == 480
print(f"target 3 MB at 480p -> {mb:.2f} MB ({mb / 3.0 * 100:.0f}% of target), not over")

ex.size_mode, ex.crf, ex.max_fps = o.MODE_QUALITY, 28, 30
f2 = str(out / "q28_30fps.mp4")
export_video(pr, f2)
p2 = probe(f2)
assert abs(p2.fps - 30) < 1.5, f"frame rate cap: {p2.fps}"
print(f"frame-rate cap: {info.fps:g} fps source -> {p2.fps:g} fps out, {os.path.getsize(f2) / o.MIB:.2f} MB")

ex.crf, ex.max_fps = 14, 0
f3 = str(out / "q14.mp4")
export_video(pr, f3)
assert os.path.getsize(f3) > os.path.getsize(f2), "better quality must give a bigger file"
print(f"quality: crf 28 -> {os.path.getsize(f2) / o.MIB:.2f} MB, crf 14 -> {os.path.getsize(f3) / o.MIB:.2f} MB")
print("OK")
