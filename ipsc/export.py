"""Render the final video (overlay + end screen) to MP4 with the original audio."""
from __future__ import annotations

import re
import subprocess
from typing import Callable, Optional

from .media import FrameReader, _popen_kwargs, ffmpeg_exe, probe
from .models import Project
from .overlay import Composer, qimage_to_rgb


def has_audio(path: str) -> bool:
    proc = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **_popen_kwargs())
    return bool(re.search(r"Stream #.*Audio", proc.stderr.decode("utf8", "ignore")))


def export_video(project: Project, out_path: str, progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None):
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
    total = int((end_all - start) * fps)
    W, H = comp.W, comp.H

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
        cmd += ["-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-map", "0:v"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(project.export.crf), "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", out_path]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
    readers = [FrameReader(t.video_path) for t in tracks]
    try:
        for k in range(total):
            if cancel and cancel():
                raise RuntimeError("Export cancelled")
            tau = start + k / fps
            ta = min(tau, end_action)
            frames = [rd.frame_at(comp.src_time(i, ta)) for i, rd in enumerate(readers)]
            img = comp.compose(tau, frames)
            proc.stdin.write(qimage_to_rgb(img).tobytes())
            if progress and k % 10 == 0:
                progress(k / max(1, total), f"Rendering frame {k}/{total}")
        proc.stdin.close()
        err = proc.stderr.read().decode("utf8", "ignore")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed:\n" + err[-2000:])
    finally:
        for rd in readers:
            rd.close()
        if proc.poll() is None:
            proc.kill()
    if progress:
        progress(1.0, "Done")
    return out_path
