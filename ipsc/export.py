"""Render the final video (overlay + end screen) to MP4 with the original audio."""
from __future__ import annotations

import os
import queue
import re
import subprocess
import tempfile
import threading
from typing import Callable, Optional

import numpy as np

from .i18n import tr as _tr
from . import outputs, overlays, retro, vertical
from . import applog
from .media import FrameReader, _popen_kwargs, ffmpeg_exe, probe
from .models import CAMERA_TOPDOWN, Project, camera_of
from .overlay import Composer, qimage_to_rgb
from .theme import COMPARE_KINDS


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


# Let an Nvidia card write the video (Settings ▸ General). It is checked before it is relied on, and
# the processor takes over if the card, its driver or this ffmpeg will not do it.
GPU = False
_gpu_ok: dict = {}


def gpu_args(ex, width: int, height: int, fps: float, duration: float, with_audio: bool):
    """The same wishes as encode_args, put to Nvidia's encoder."""
    head = ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-spatial-aq", "1"]
    if ex.size_mode == outputs.MODE_SIZE:
        kbps = outputs.size_to_video_kbps(ex.target_mb, duration,
                                          outputs.audio_kbps_for(ex.size_mode) if with_audio else 0)
        return head + ["-multipass", "fullres", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 2)}k",
                       "-bufsize", f"{int(kbps * 4)}k", "-pix_fmt", "yuv420p"]
    cap = outputs.quality_cap_kbps(height, fps)
    return head + ["-cq", str(int(ex.crf)), "-b:v", "0", "-maxrate", f"{cap}k", "-bufsize", f"{int(cap * 2)}k",
                   "-pix_fmt", "yuv420p"]


def gpu_works(args, width: int, height: int) -> bool:
    """Whether the card really encodes a few frames of this size with these settings."""
    key = (width, height, tuple(args))
    if key not in _gpu_ok:
        cmd = [ffmpeg_exe(), "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={width}x{height}:r=30:d=0.4",
               *args, "-f", "null", "-"]
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, **_popen_kwargs())
            said = p.stderr.decode("utf8", "ignore").strip()
            _gpu_ok[key] = p.returncode == 0
        except (OSError, subprocess.SubprocessError) as e:
            said, _gpu_ok[key] = str(e), False
        if _gpu_ok[key]:
            applog.step("export on the graphics card", size=f"{width}x{height}")
        else:
            applog.warn("the graphics card cannot encode, using the processor: %s",
                        " / ".join(said.splitlines()[:3])[:400])
    return _gpu_ok[key]


class UnplayableFile(RuntimeError):
    """Written to the end, and yet nothing can open it."""


class EncoderFailed(RuntimeError):
    """ffmpeg stopped before the end."""


def playable(path: str) -> None:
    """Make sure what we just wrote actually opens. Better to say so than to hand over a dead file."""
    import cv2
    if not os.path.exists(path) or os.path.getsize(path) < 1024:
        raise UnplayableFile(_tr("The export produced no usable file."))
    cap = cv2.VideoCapture(path)
    try:
        ok = cap.isOpened() and cap.read()[0]
    finally:
        cap.release()
    if not ok:
        raise UnplayableFile(
            _tr("The exported file could not be opened after writing, so it would not play. "
            "This usually means the encoder was interrupted. Please try again, and if it keeps "
            "happening send the stage file so I can reproduce it."))


def export_video(project: Project, out_path: str, progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None, force_audio: bool = False,
                 force_fps: float = 0.0, allow_gpu: bool = True,
                 post: Optional[Callable[[np.ndarray, float], np.ndarray]] = None):
    """Render one stage.

    force_audio adds a silent track when the video has none. Joining a match copies streams rather
    than re-encoding, and that only works if every part has the same streams - so a silent stage
    still needs an audio track to sit next to one that has sound.

    force_fps pins the output frame rate exactly, up or down. max_fps only ever caps, which is
    right for a stage on its own but wrong inside a match: a 24 fps stage next to a 30 fps title
    card cannot be joined by copying streams, and the result is a file with nonsense timestamps
    that plays until the first join and then stops.

    allow_gpu=False keeps to the processor whatever the setting says. A match needs it: its parts
    are joined by copying, so they must all come from the same encoder.

    post is given every finished picture (RGB) and its time from the start, and returns what is to be written. It is how
    a match lays a transition over the ends of a stage without compressing it twice.
    """
    applog.step("export start", out=os.path.basename(out_path),
                mode=getattr(project.export, "size_mode", "?"),
                crf=getattr(project.export, "crf", "?"),
                aspect=getattr(project.export, "aspect", "") or "16:9",
                fps=force_fps or getattr(project.export, "max_fps", 0),
                tracks=len(project.tracks))
    project = overlays.for_export(project)
    n = 2 if project.mode == "sbs" else 1
    tracks = project.tracks[:n]
    for t in tracks:
        if t.beep_time is None:
            raise ValueError(_tr("{0}: start beep is not set", t.shooter.name()))
    infos = [probe(t.video_path) for t in tracks]
    if project.mode == "sbs" and n == 2 and (project.layout == "ghost" or (
            any(e.enabled and e.kind in COMPARE_KINDS for e in project.theme.elements)
            and all(camera_of(project, t) == CAMERA_TOPDOWN for t in tracks))):
        from .register import align
        try:                                   # line the two bays up exactly (cached after the first time)
            align(tracks[0].video_path, tracks[1].video_path,
                  (lambda v, m="": progress(0.1 * v, m)) if progress else None)
        except Exception:  # noqa: BLE001 – export unaligned rather than fail
            applog.quiet("the two bays couldn't be lined up, so the export is without it", major=True)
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
    vert = getattr(project.export, "aspect", "") == "9:16" and not comp.upright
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
    extra = None
    if retro.on(project):
        try:
            extra = _retro_sound(project, start, end_action, end_all)
        except Exception as e:  # noqa: BLE001 - it is only the music
            applog.warn("no music: %s", e)
    if extra:
        cmd += ["-i", extra]
        film = "".join(f"[{k}:a]" for k in audio_inputs)
        n_a = len(audio_inputs)
        flt = (f"{film}amix=inputs={n_a}:duration=longest:normalize=0,afade=t=out:st={fade_st:.3f}:d=0.6,"
               f"aformat=sample_rates=48000:channel_layouts=stereo[f];[f][{n_a + 1}:a]amix=inputs=2:duration=longest:"
               f"normalize=0,alimiter=limit=0.95,apad[a]") if n_a else f"[{n_a + 1}:a]apad[a]"
        audio_inputs.append(n_a + 1)
        cmd += ["-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:a", "aac",
                "-b:a", f"{outputs.audio_kbps_for(project.export.size_mode)}k", "-shortest"]
    elif audio_inputs:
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
    ways = [encode_args(ex, W, H, out_fps, end_all - start, bool(audio_inputs))]
    if GPU and allow_gpu:
        card = gpu_args(ex, W, H, out_fps, end_all - start, bool(audio_inputs))
        if gpu_works(card, W, H):
            ways.insert(0, card)
    tail = ["-r", f"{out_fps:.6f}"] if force_fps or out_fps < fps - 0.01 else []   # pinned, or capped
    tail += ["-movflags", "+faststart", out_path]
    for n_way, way in enumerate(ways):
        try:
            _render(cmd + way + tail, comp, tracks, start, end_action, fps, total, vert, out_path, progress, cancel, post)
            playable(out_path)
            break
        except (EncoderFailed, UnplayableFile) as e:
            if n_way == len(ways) - 1:
                raise
            applog.warn("the graphics card failed part way, starting over on the processor: %s", str(e)[-300:])
    if extra:
        os.unlink(extra)
    if progress:
        progress(1.0, _tr("Done"))
    return out_path


def _retro_sound(project, start, end_action, end_all) -> str:
    """The tune as a sound file, to go with the film's own sound."""
    import tempfile
    import wave
    from . import retro_sound
    a = retro_sound.mix(end_all - start, *retro.plan(project, start, end_action, end_all))
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="ipsc-sound-")
    os.close(fd)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(retro_sound.SR)
        w.writeframes((a * 32767).astype("<i2").tobytes())
    return path


def _render(cmd, comp, tracks, start, end_action, fps, total, vert, out_path, progress, cancel, post=None):
    """Draw every frame and hand it to ffmpeg.

    Reading, drawing and writing each have a thread, so a frame is being read while the last one is
    drawn and the one before that is written. In a line they waited for one another.
    """
    # stderr goes to a file: nobody reads it until the end, and a full pipe would stop ffmpeg dead
    with tempfile.TemporaryFile() as said:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=said, **_popen_kwargs())
        readers = [FrameReader(t.video_path) for t in tracks]
        stop = threading.Event()
        todo: "queue.Queue" = queue.Queue(maxsize=4)
        drawn: "queue.Queue" = queue.Queue(maxsize=4)
        trouble = []

        def put(q, item):
            while not stop.is_set():
                try:
                    q.put(item, timeout=0.1)
                    return
                except queue.Full:
                    pass

        def read():
            try:
                for k in range(total):
                    if stop.is_set():
                        return
                    tau = start + k / fps
                    ta = min(tau, end_action)
                    put(todo, (k, tau, [rd.frame_at(comp.src_time(i, ta)) for i, rd in enumerate(readers)]))
                put(todo, None)
            except Exception as e:  # noqa: BLE001 - told to the caller below
                trouble.append(e)
                stop.set()

        def write():
            n = 0
            try:
                while not stop.is_set():
                    try:
                        img = drawn.get(timeout=0.1)
                    except queue.Empty:
                        continue
                    if img is None:
                        return
                    rgb = qimage_to_rgb(img)
                    if vert:
                        rgb = vertical.to_vertical(rgb)
                    if post is not None:
                        rgb = post(rgb, n / fps)
                    n += 1
                    proc.stdin.write(memoryview(np.ascontiguousarray(rgb)))
            except OSError:
                trouble.append(EncoderFailed(_tr("ffmpeg stopped")))
                stop.set()
            except Exception as e:  # noqa: BLE001
                trouble.append(e)
                stop.set()

        threads = [threading.Thread(target=read, daemon=True), threading.Thread(target=write, daemon=True)]
        finished = False
        try:
            for th in threads:
                th.start()
            while not stop.is_set():
                if cancel and cancel():
                    raise RuntimeError(_tr("Export cancelled"))
                try:
                    item = todo.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    put(drawn, None)
                    threads[1].join()
                    break
                k, tau, frames = item
                put(drawn, comp.compose(tau, frames))
                if progress and k % 10 == 0:
                    progress(k / max(1, total), _tr("Rendering frame {0}/{1}", k, total))
            if trouble and not isinstance(trouble[0], EncoderFailed):
                raise trouble[0]
            try:
                proc.stdin.close()
            except OSError:
                pass
            if proc.wait() != 0 or trouble:
                said.seek(0)
                raise EncoderFailed(_tr("ffmpeg failed:\n") + said.read().decode("utf8", "ignore")[-2000:])
            finished = True
        finally:
            stop.set()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            for th in threads:
                if th.is_alive():
                    th.join(timeout=10)
            for rd in readers:
                rd.close()
            if not finished:
                # A half-written mp4 has no moov atom, so nothing will play it. Leaving one behind
                # looks exactly like "the export produced a broken file" - cancelling is the common
                # way to get here, since Escape cancels the progress dialog.
                try:
                    if os.path.exists(out_path):
                        os.remove(out_path)
                except OSError:
                    pass
