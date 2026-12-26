"""Output profiles: how big the exported video is, in pixels and in megabytes.

Two independent choices:
  * **resolution** – how many pixels (0 = keep the source size);
  * **weight** – either a *quality* setting (constant quality, the file ends up as big as it needs
    to be) or a *target file size* (the encoder aims at a number of megabytes).

A handful of presets combine the two for the places a stage video usually goes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .i18n import tr as _tr

MODE_QUALITY = "quality"
MODE_SIZE = "size"

AUDIO_KBPS_GOOD = 192
AUDIO_KBPS_SMALL = 128
MIB = 1024 * 1024


@dataclass(frozen=True)
class Preset:
    key: str
    name: str
    note: str
    height: int           # 0 = keep the source resolution
    mode: str             # MODE_QUALITY or MODE_SIZE
    crf: int = 18
    target_mb: float = 24.0
    max_fps: int = 0      # 0 = keep the source frame rate
    aspect: str = ""      # "" = as composed; "9:16" = vertical, for Reels and Stories


PRESETS: List[Preset] = [
    Preset("source", _tr("Original size, best quality"), _tr("No downscaling. For archiving or editing further."),
           height=0, mode=MODE_QUALITY, crf=15),
    Preset("youtube4k", _tr("YouTube / Vimeo – 4K"), _tr("2160p. Use only if the source really is 4K."),
           height=2160, mode=MODE_QUALITY, crf=18),
    Preset("youtube", _tr("YouTube / Vimeo – 1080p"), _tr("1080p at high quality. The usual choice for uploading."),
           height=1080, mode=MODE_QUALITY, crf=18),
    Preset("web", _tr("Web page / embedding"), _tr("1080p, noticeably smaller file. Fine for a club site."),
           height=1080, mode=MODE_QUALITY, crf=23),
    Preset("messaging", _tr("Messaging / chat apps"), _tr("720p, aims at about 24 MB so it sends without complaint."),
           height=720, mode=MODE_SIZE, target_mb=24.0),
    Preset("small", _tr("Small file – email, slow upload"), _tr("720p at 30 fps, aims at about 9 MB."),
           height=720, mode=MODE_SIZE, target_mb=9.0, max_fps=30),
    # Instagram publishes: aspect 1.91:1 to 9:16, minimum 720 px, at least 30 fps. 1080x1920 is the
    # recommended size for Reels and Stories; H.264 in MP4 with AAC. Reels run to 20 minutes but are
    # not pushed to new viewers past 3, so the dialog warns beyond that rather than refusing.
    Preset("instagram", _tr("Instagram – Reels / Stories"), _tr("1080x1920 vertical (9:16) at 30 fps. The clip is "
           "fitted across the full width over a blurred backdrop, so nothing is cropped away."),
           height=1920, mode=MODE_QUALITY, crf=20, max_fps=30, aspect="9:16"),
    Preset("custom", _tr("Custom"), _tr("Your own settings below."), height=1080, mode=MODE_QUALITY, crf=18),
]

CUSTOM = "custom"

# Heights offered in the dropdown; 0 means "same as the source video".
HEIGHTS = [(0, _tr("Same as source")), (2160, "2160p (4K)"), (1440, "1440p"), (1080, _tr("1080p (Full HD)")),
           (720, _tr("720p (HD)")), (480, "480p")]

QUALITIES = [(14, _tr("Best – large files")), (18, _tr("High")), (23, _tr("Good")), (28, _tr("Small files"))]

FPS_CHOICES = [(0, _tr("Same as source")), (60, _tr("60 fps")), (30, _tr("30 fps"))]


def by_key(key: str) -> Preset:
    for p in PRESETS:
        if p.key == key:
            return p
    return PRESETS[-1]


def match(height: int, mode: str, crf: int, target_mb: float, max_fps: int) -> str:
    """Which preset these settings correspond to, or "custom"."""
    for p in PRESETS:
        if p.key == CUSTOM or p.height != height or p.mode != mode or p.max_fps != max_fps:
            continue
        if p.mode == MODE_QUALITY and p.crf == crf:
            return p.key
        if p.mode == MODE_SIZE and abs(p.target_mb - target_mb) < 0.05:
            return p.key
    return CUSTOM


# ---------------------------------------------------------------------------------------------
# bitrates
# ---------------------------------------------------------------------------------------------
# Quality is x264's CRF, which is a number nobody should have to know. These are the steps the UI
# offers, with what each one actually costs and looks like.
QUALITY_STEPS = [
    (16, _tr("Maximum"), _tr("Keeps everything, including the grain. Files roughly twice the size of High.")),
    (18, _tr("Very high"), _tr("Visually lossless on most footage. For archiving a run you care about.")),
    (20, _tr("High"), _tr("The default. No visible loss on a stage video, and a sensible size.")),
    (23, _tr("Good"), _tr("A little softer in fast movement. Hard to fault on a phone screen.")),
    (26, _tr("Smaller"), _tr("Visible softening when the camera whips. Fine for a quick share.")),
    (29, _tr("Smallest"), _tr("Clearly soft. Only when the file size really matters.")),
]


def quality_name(crf: int) -> str:
    best = min(QUALITY_STEPS, key=lambda s: abs(s[0] - int(crf)))
    return best[1]


def quality_note(crf: int) -> str:
    best = min(QUALITY_STEPS, key=lambda s: abs(s[0] - int(crf)))
    return best[2]


STANDARD_FPS = (24, 25, 30, 50, 60)


def fps_ceiling(source_rates) -> int:
    """The highest frame rate worth offering for a set of source clips: the slowest of them.

    Going above it would mean inventing frames that were never filmed - duplicating them, which
    judders on a pan and makes the file bigger for nothing. Going below only drops frames, which is
    a real choice. So one 30 fps clip among 60 fps ones caps the whole export at 30.
    """
    rates = [float(r) for r in source_rates if r and r > 0]
    if not rates:
        return 30
    low = min(rates)
    usable = [f for f in STANDARD_FPS if f <= low + 0.3]
    return usable[-1] if usable else int(round(low))


def fps_choices(source_rates):
    """Every frame rate that can honestly be produced from this footage, slowest first."""
    top = fps_ceiling(source_rates)
    out = [f for f in STANDARD_FPS if f <= top]
    return out or [top]


def quality_cap_kbps(height: int, fps: float) -> int:
    """An upper bitrate limit for constant-quality encoding, so a grainy, noisy stage video can't
    produce an absurd file.

    Deliberately generous - several times what video sites suggest for upload. This is a safety net
    against a pathological file, not a target: inside it, the quality setting decides the size.
    Scaled with the frame rate, because twice the frames need about twice the bits.
    """
    base = {2160: 100000, 1440: 55000, 1080: 32000, 720: 18000, 480: 10000}
    for h in sorted(base):
        if height <= h:
            cap = base[h]
            break
    else:
        cap = base[2160]
    return int(cap * max(0.5, float(fps) / 30.0))


def size_to_video_kbps(target_mb: float, duration_s: float, audio_kbps: int,
                       headroom: float = 0.97) -> int:
    """Video bitrate that lands a file of `duration_s` close to `target_mb` megabytes.

    The container and the encoder both overshoot slightly, so aim a little under the target.
    """
    duration_s = max(0.1, float(duration_s))
    total_kbps = target_mb * MIB * 8 / duration_s / 1000.0
    return max(150, int(total_kbps * headroom - audio_kbps))


def audio_kbps_for(mode: str) -> int:
    return AUDIO_KBPS_SMALL if mode == MODE_SIZE else AUDIO_KBPS_GOOD


def source_kbps(path: str, duration_s: float) -> float:
    """The source file's own overall bitrate, from its size on disk. 0 if it can't be worked out."""
    import os
    try:
        if duration_s and duration_s > 0.1:
            return os.path.getsize(path) * 8 / duration_s / 1000.0
    except OSError:
        pass
    return 0.0


# bits per pixel at quality 18, measured on real 1080p head-cam footage
BPP_AT_18 = 0.40
REF_PIXELS = 1920 * 1080


def quality_kbps(crf: int, width: int, height: int, fps: float, src_kbps: float = 0.0,
                 src_pixels: int = 0) -> float:
    """Roughly what bitrate constant-quality encoding will use.

    Two things bound it: the quality setting itself, and how much detail the source actually holds —
    re-encoding a soft, already-compressed clip at top quality cannot invent bits that were never
    there. Taking the lower of the two keeps the estimate sane for both grainy head-cam video and
    clean, simple footage.
    """
    pixels = max(1, width * height)
    bpp = BPP_AT_18 * (2.0 ** ((18 - crf) / 6.0))
    bpp *= (pixels / REF_PIXELS) ** -0.25          # smaller pictures need more bits per pixel
    kbps = bpp * pixels * fps / 1000.0
    if src_kbps > 0:
        scale = (pixels / max(1, src_pixels)) if src_pixels else 1.0
        # re-encoding costs roughly twice the source bitrate at quality 18: the camera's own encoder
        # had more time, and the overlay adds sharp edges that cost bits
        anchor = src_kbps * min(1.0, scale) * 1.8 * (2.0 ** ((18 - crf) / 9.0))
        kbps = min(kbps, anchor)
    return min(kbps, quality_cap_kbps(height, fps))


def estimate_bytes(mode: str, crf: int, target_mb: float, width: int, height: int, fps: float,
                   duration_s: float, with_audio: bool, src_kbps: float = 0.0,
                   src_pixels: int = 0) -> Optional[int]:
    """Roughly how big the file will be, in bytes.

    For a target size this is the target. For constant quality it is an estimate: how many bits a
    stage video needs varies a lot with the footage (dust, foliage and gun smoke cost far more than
    a plain bay), so treat it as a guide rather than a promise.
    """
    duration_s = max(0.1, float(duration_s))
    audio_bits = (audio_kbps_for(mode) * 1000 * duration_s) if with_audio else 0
    if mode == MODE_SIZE:
        return int(target_mb * MIB)
    kbps = quality_kbps(crf, width, height, fps, src_kbps, src_pixels)
    return int((kbps * 1000 * duration_s + audio_bits) / 8)


def estimate_range(mode: str, crf: int, target_mb: float, width: int, height: int, fps: float,
                   duration_s: float, with_audio: bool, src_kbps: float = 0.0,
                   src_pixels: int = 0):
    """(low, high) bytes. Constant quality is given as a range because the footage decides."""
    mid = estimate_bytes(mode, crf, target_mb, width, height, fps, duration_s, with_audio,
                         src_kbps, src_pixels)
    if mid is None:
        return None, None
    if mode == MODE_SIZE:
        return int(mid * 0.75), mid
    return int(mid * 0.7), int(mid * 1.4)


def describe_size(mode: str, low, high) -> str:
    if low is None:
        return "–"
    if mode == MODE_SIZE:
        return _tr("about {0} or just under", human_size(high))
    return f"{human_size(low)} – {human_size(high)}"


def human_size(n_bytes: Optional[float]) -> str:
    if n_bytes is None:
        return "–"
    mb = n_bytes / MIB
    if mb >= 1024:
        return _tr("{0:.2f} GB", mb / 1024)
    if mb >= 10:
        return _tr("{0:.0f} MB", mb)
    return _tr("{0:.1f} MB", mb)
