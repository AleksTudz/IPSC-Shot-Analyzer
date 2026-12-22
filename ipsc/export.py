"""Render the final video (overlay + end screen) to MP4 with the original audio."""
from __future__ import annotations

import os
import re
import subprocess
from typing import Callable, Optional

from . import outputs, vertical
from . import applog
from .media import FrameReader, _popen_kwargs, ffmpeg_exe, probe
from .models import Project
from .overlay import Composer, qimage_to_rgb


def has_audio(path: str) -> bool:
    proc = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **_popen_kwargs())
    return bool(re.search(r"Stream #.*Audio", proc.stderr.decode("utf8", "ignore")))


def encode_args(ex, width: int, height: int, fps: float, duration: float, with_audio: bool):
    """ffmpeg's video options for the wanted quality or file size."""
    if ex.size_mode == outputs.MODE_SIZE:
        # aim at a number of megabytes: average bitrate, with a ceiling so busy moments can't blow
        # the size, and a slower preset because every bit counts when the bitrate is fixed
        kbps = outputs.size_to_video_kbps(ex.target_mb, duration,
                                          outputs.audio_kbps_for(ex.size_mode) if with_audio else 0)
        # no tight maxrate/bufsize here: the result card is several seconds of a still image, and a
        # small buffer stops the encoder spending the budget elsewhere, so the file lands far under
        # the target. A buffer the length of the clip lets it even the bitrate out over the whole file.
        return ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{kbps}k",
                "-maxrate", f"{int(kbps * 3)}k", "-bufsize", f"{int(kbps * duration)}k",
                "-pix_fmt", "yuv420p"]
    cap = outputs.quality_cap_kbps(height, fps)
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(ex.crf),
            "-maxrate", f"{cap}k", "-bufsize", f"{int(cap * 2)}k", "-pix_fmt", "yuv420p"]


def playable(path: str) -> None:
    """Make sure what we just wrote actually opens. Better to say so than to hand over a dead file."""
    import cv2
    if not os.path.exists(path) or os.path.getsize(path) < 1024:
        raise RuntimeError("The export produced no usable file.")
    cap = cv2.VideoCapture(path)
    try:
        ok = cap.isOpened() and cap.read()[0]
    finally:
        cap.release()
    if not ok:
        raise RuntimeError(
            "The exported file could not be opened after writing, so it would not play. "
            "This usually means the encoder was interrupted. Please try again, and if it keeps "
            "happening send the stage file so I can reproduce it.")


def export_video(project: Project, out_path: str, progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None, force_audio: bool = False,
                 force_fps: float = 0.0):
    """Render one stage.

    force_audio adds a silent track when the video has none. Joining a match copies streams rather
    than re-encoding, and that only works if every part has the same streams - so a silent stage
    still needs an audio track to sit next to one that has sound.

    force_fps pins the output frame rate exactly, up or down. max_fps only ever caps, which is
    right for a stage on its own but wrong inside a match: a 24 fps stage next to a 30 fps title
    card cannot be joined by copying streams, and the result is a file with nonsense timestamps
    that plays until the first join and then stops.
    """
    applog.step("export start", out=os.path.basename(out_path),
                mode=getattr(project.export, "size_mode", "?"),
                crf=getattr(project.export, "crf", "?"),
                aspect=getattr(project.export, "aspect", "") or "16:9",
                fps=force_fps or getattr(project.export, "max_fps", 0),
                tracks=len(project.tracks))
    n = 2 if project.mode == "sbs" else 1
    tracks = project.tracks[:n]
    for t in tracks:
        if t.beep_time is None:
            raise ValueError(f"{t.shooter.name()}: start beep is not set")
    infos = [probe(t.video_path) for t in tracks]
    if project.mode == "sbs" and project.layout == "ghost" and n == 2:
        from .register import align
        try:                                   # line the two bays up exactly (cached after the first time)
            align(tracks[0].video_path, tracks[1].video_path,
                  (lambda v, m="": progress(0.1 * v, m)) if progress else None)
        except Exception:  # noqa: BLE001 – export unaligned rather than fail
            pass
    comp = Composer(project, infos)
    start, end_action, end_all = comp.tau_range()
    fps = infos[0].fps
    cap_fps = project.export.max_fps
    out_fps = float(force_fps) if force_fps else (
        float(cap_fps) if cap_fps and cap_fps < fps else fps)
    total = int((end_all - start) * fps)
    W, H = comp.W, comp.H
    # a vertical output is a reframe of the composed picture, not a different composition: the
    # overlay keeps its layout and the whole width survives, fitted over a blurred backdrop
    vert = getattr(project.export, "aspect", "") == "9:16"
    if vert:
        W, H = vertical.REEL_W, vertical.REEL_H

    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", f"{fps:.6f}", "-i", "-"]
    audio_inputs = []
    for i, t in enumerate(tracks):
        if has_audio(t.video_path):
            a0 = max(0.0, t.beep_time + start)
            cmd += ["-ss", f"{a0:.4f}", "-t", f"{end_action - start:.4f}", "-i", t.video_path]
            audio_inputs.append(len(audio_inputs) + 1)
    fade_st = max(0.0, end_action - start - 0.6)
    if audio_inputs:
        ins = "".join(f"[{k}:a]" for k in audio_inputs)
        mix = f"amix=inputs={len(audio_inputs)}:duration=longest:normalize=0," if len(audio_inputs) > 1 else ""
        flt = f"{ins}{mix}afade=t=out:st={fade_st:.3f}:d=0.6,apad[a]"
        a_kbps = outputs.audio_kbps_for(project.export.size_mode)
        cmd += ["-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:a", "aac",
                "-b:a", f"{a_kbps}k", "-shortest"]
    elif force_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "128k", "-shortest"]
    else:
        cmd += ["-map", "0:v"]
    ex = project.export
    cmd += encode_args(ex, W, H, out_fps, end_all - start, bool(audio_inputs))
    if force_fps or out_fps < fps - 0.01:         # pinned exactly, or capped by dropping frames
        cmd += ["-r", f"{out_fps:.6f}"]
    cmd += ["-movflags", "+faststart", out_path]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
    readers = [FrameReader(t.video_path) for t in tracks]
    finished = False
    try:
        for k in range(total):
            if cancel and cancel():
                raise RuntimeError("Export cancelled")
            tau = start + k / fps
            ta = min(tau, end_action)
            frames = [rd.frame_at(comp.src_time(i, ta)) for i, rd in enumerate(readers)]
            img = comp.compose(tau, frames)
            rgb = qimage_to_rgb(img)
            if vert:
                rgb = vertical.to_vertical(rgb[:, :, ::-1])[:, :, ::-1]
            proc.stdin.write(rgb.tobytes())
            if progress and k % 10 == 0:
                progress(k / max(1, total), f"Rendering frame {k}/{total}")
        proc.stdin.close()
        err = proc.stderr.read().decode("utf8", "ignore")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed:\n" + err[-2000:])
        finished = True
    finally:
        for rd in readers:
            rd.close()
        if proc.poll() is None:
            proc.kill()
        if not finished:
            # A half-written mp4 has no moov atom, so nothing will play it. Leaving one behind
            # looks exactly like "the export produced a broken file" - cancelling is the common
            # way to get here, since Escape cancels the progress dialog.
            try:
                if os.path.exists(out_path):
                    os.remove(out_path)
            except OSError:
                pass
    playable(out_path)
    if progress:
        progress(1.0, "Done")
    return out_path
