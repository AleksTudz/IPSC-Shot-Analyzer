"""Render a whole match as one film: title card, the stages in order, and whatever else you added.

Each stage goes through the ordinary stage export, so a match inherits every feature a stage has -
trim, result screens, bullet holes, intro animations, the stage-win treatment, the Instagram
reframe - with nothing duplicated here. The parts are then joined by copying streams rather than
re-encoding, so nothing is compressed twice.

Copying streams is only possible when every part carries the same streams, which is what shapes this
module: one output spec for the whole match, and every part - stage, clip or title card - made to
match it, silent audio included. A clip you drop in is the only thing that really has to be
re-encoded, because it arrives in whatever shape the camera gave it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from typing import Callable, List, Optional, Tuple

from . import outputs, vertical

from .match import KIND_CLIP, KIND_STAGE, Entry, Match
from .export import export_video, has_audio
from .media import _popen_kwargs, ffmpeg_exe, probe
from .models import Project

AUDIO_RATE, AUDIO_CH, AUDIO_KBPS = 48000, 2, 128


def _run(cmd: List[str], what: str) -> None:
    p = subprocess.run(cmd, capture_output=True, **_popen_kwargs())
    if p.returncode != 0:
        err = p.stderr.decode("utf8", "ignore").strip().splitlines()
        raise RuntimeError(f"{what} failed: {err[-1] if err else 'ffmpeg gave no reason'}")


def source_fps(entry: Entry, match: Match) -> float:
    """The frame rate of the footage behind an entry, 0 when it cannot be read."""
    p = entry.abs_path(match.base_dir)
    if not p or not os.path.exists(p):
        return 0.0
    try:
        if entry.kind == KIND_CLIP:
            return float(probe(p).fps or 0.0)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        rates = [float(probe(t["video_path"]).fps or 0.0) for t in d.get("tracks", [])[:2]
                 if t.get("video_path") and os.path.exists(t["video_path"])]
        return min(rates) if rates else 0.0
    except Exception:
        return 0.0


def source_rates(match: Match) -> List[float]:
    """Every included entry's frame rate, for working out what the film can honestly be."""
    return [r for r in (source_fps(e, match) for e in match.ordered()) if r > 0]


def fps_for(match: Match) -> float:
    """What this match exports at: the chosen rate, or the fastest the footage supports."""
    chosen = int(getattr(match.export, "fps", 0) or 0)
    allowed = outputs.fps_choices(source_rates(match))
    if chosen and chosen in allowed:
        return float(chosen)
    return float(allowed[-1])


def spec_for(match: Match) -> Tuple[int, int, float]:
    """The one shape every part of this match is made in: width, height, frame rate."""
    ex = match.export
    fps = fps_for(match)
    if getattr(ex, "aspect", "") == "9:16":
        return vertical.REEL_W, vertical.REEL_H, fps
    h = int(ex.max_height or 1080)
    w = int(round(h * 16 / 9))
    return w - (w % 2), h - (h % 2), fps


def _encode_args(crf: int) -> List[str]:
    return ["-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CH)]


def render_stage(entry: Entry, match: Match, out_path: str,
                 progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None) -> str:
    """One stage, rendered with the match's output settings rather than its own."""
    path = entry.abs_path(match.base_dir)
    with open(path, encoding="utf-8") as f:
        pr = Project.from_json(f.read())
    w, h, fps = spec_for(match)
    # the match decides the shape; everything else about the stage is left alone
    pr.export.max_height = h if getattr(match.export, "aspect", "") != "9:16" else 0
    pr.export.aspect = getattr(match.export, "aspect", "")
    pr.export.max_fps = int(fps)
    pr.export.size_mode = outputs.MODE_QUALITY
    pr.export.crf = int(match.export.crf or 20)
    # fps is pinned, not capped: a 24 fps stage beside a 30 fps title card cannot be joined by
    # copying streams, and the join produces a file that stops at the first boundary
    if abs(float(entry.gain) - 1.0) < 1e-6:
        export_video(pr, out_path, progress=progress, cancel=cancel, force_audio=True, force_fps=fps)
        return out_path
    raw = out_path + ".raw.mp4"
    export_video(pr, raw, progress=progress, cancel=cancel, force_audio=True, force_fps=fps)
    try:
        apply_gain(raw, entry.gain, out_path)
    finally:
        try:
            os.remove(raw)
        except OSError:
            pass
    return out_path


def _vol(gain: float) -> str:
    return f"volume={max(0.0, float(gain)):.3f}"


def apply_gain(path: str, gain: float, out_path: str) -> str:
    """Change a finished part's sound level without touching its picture.

    The video is copied, so this costs an audio re-encode and nothing else - which is why a stage
    can have its level set without being rendered again.
    """
    _run([ffmpeg_exe(), "-y", "-v", "error", "-i", path, "-c:v", "copy", "-af", _vol(gain),
          "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CH),
          "-movflags", "+faststart", out_path], "setting the sound level")
    return out_path


def render_clip(entry: Entry, match: Match, out_path: str) -> str:
    """A video that is not a stage: trimmed, levelled, fitted to the match's shape, never cropped."""
    src = entry.abs_path(match.base_dir)
    w, h, fps = spec_for(match)
    # scale to fit and pad - the same reasoning as the vertical reframe: cutting the sides off
    # someone's footage to make it fit is not ours to do
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps:g}")
    start, length = entry.span()
    cmd = [ffmpeg_exe(), "-y", "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]          # before -i: seeks rather than decoding and throwing away
    cmd += ["-i", src]
    if length:
        cmd += ["-t", f"{length:.3f}"]
    cmd += ["-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    if has_audio(src):
        cmd += ["-filter_complex", f"[0:v]{vf}[v];[0:a]{_vol(entry.gain)},aresample={AUDIO_RATE}[a]",
                "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a"]
    cmd += _encode_args(int(match.export.crf or 20)) + ["-shortest", "-movflags", "+faststart", out_path]
    _run(cmd, f"preparing “{entry.label or entry.title}”")
    return out_path


def render_intro(match: Match, out_path: str) -> str:
    """The title card: a picture if there is one, the match's name over it, held then faded."""
    import numpy as np
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter

    from .overlay import Style, draw_text, qimage_to_rgb
    from .theme import default_theme

    w, h, fps = spec_for(match)
    intro = match.intro
    secs = max(0.5, float(intro.seconds or 4.0))
    total = int(round(secs * fps))
    sty = Style(default_theme(), {})
    s = w / 1920.0

    back = None
    if intro.image and os.path.exists(intro.image):
        img = QImage(intro.image)
        if not img.isNull():
            back = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)

    in_f = max(1, int(fps * (intro.in_ms or 600) / 1000.0))
    out_f = max(1, int(fps * (intro.out_ms or 600) / 1000.0))
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-",
           "-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += _encode_args(int(match.export.crf or 20)) + ["-shortest", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
    try:
        for k in range(total):
            fade = min(1.0, k / in_f) * min(1.0, (total - k) / out_f)
            frame = QImage(w, h, QImage.Format.Format_RGB888)
            frame.fill(QColor(8, 11, 15))
            p = QPainter(frame)
            p.setRenderHint(QPainter.Antialiasing)
            p.setOpacity(fade)
            if back is not None:
                p.drawImage((w - back.width()) // 2, (h - back.height()) // 2, back)
                p.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, 120))
            ty, tx, flag = intro_text_box(intro, w, h)
            if intro.title:
                draw_text(p, tx, ty, intro.title.upper(), sty.font(96 * s, "xb", spacing=4 * s),
                          sty.col("text"), flag)
            if intro.subtitle:
                draw_text(p, tx, ty + h * 0.13, intro.subtitle.upper(),
                          sty.font(42 * s, "sb", spacing=6 * s), sty.col("label"), flag)
            p.end()
            proc.stdin.write(qimage_to_rgb(frame).tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode("utf8", "ignore")
        if proc.wait() != 0:
            raise RuntimeError(f"rendering the title card failed: {err.strip().splitlines()[-1:]}")
    finally:
        if proc.poll() is None:
            proc.kill()
    return out_path


def intro_text_box(intro, w: int, h: int):
    """Where the title card's words sit: (y, x, alignment flag) for the chosen placement."""
    from PySide6.QtCore import Qt
    y = {"top": 0.16, "center": 0.40, "bottom": 0.66}.get(getattr(intro, "text_pos", "center"), 0.40) * h
    align = getattr(intro, "text_align", "center")
    if align == "left":
        return y, w * 0.07, Qt.AlignLeft
    if align == "right":
        return y, w * 0.93, Qt.AlignRight
    return y, w / 2, Qt.AlignHCenter


def shape_of(path: str):
    """(width, height, fps) as the container reports them."""
    import cv2
    c = cv2.VideoCapture(path)
    try:
        return (int(c.get(cv2.CAP_PROP_FRAME_WIDTH)), int(c.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                round(float(c.get(cv2.CAP_PROP_FPS) or 0.0), 2))
    finally:
        c.release()


def concat(parts: List[str], out_path: str) -> str:
    """Join by copying streams - no second compression pass.

    Copying only works when every part has the same shape and frame rate. A mismatch does not fail
    here, it produces a file with nonsense timestamps that plays up to the first join and then
    stops, so the parts are checked first and a mismatch is an error rather than a bad file.
    """
    if not parts:
        raise RuntimeError("Nothing to export: no entries are ticked.")
    shapes = {p: shape_of(p) for p in parts}
    first = shapes[parts[0]]
    odd = [p for p in parts if shapes[p] != first]
    if odd:
        got = ", ".join(f"{os.path.basename(p)} {shapes[p][0]}x{shapes[p][1]} @ {shapes[p][2]}" for p in odd)
        raise RuntimeError(
            f"The parts of this match do not match each other, so they cannot be joined without "
            f"re-encoding: expected {first[0]}x{first[1]} @ {first[2]} fps, but got {got}. "
            f"This is a bug - please report it with the stage files.")
    lst = out_path + ".parts.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '" + os.path.abspath(p).replace("'", "'\\''") + "'\n")
    try:
        _run([ffmpeg_exe(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
              "-c", "copy", "-movflags", "+faststart", out_path], "joining the clips")
    finally:
        try:
            os.remove(lst)
        except OSError:
            pass
    return out_path


def add_bed(video: str, match: Match, out_path: str) -> str:
    """Lay music under the whole film, ducked under the clips' own sound unless told otherwise."""
    a = match.audio
    gain = max(0.0, min(1.0, float(a.gain if a.gain is not None else 0.35)))
    dur = float(probe(video).duration or 0.0)
    fo = max(0.0, dur - float(a.fade_out or 0.0))
    bed = (f"[1:a]volume={gain:.3f},afade=t=in:st=0:d={float(a.fade_in or 0):.2f},"
           f"afade=t=out:st={fo:.2f}:d={float(a.fade_out or 0):.2f}[bed]")
    # No -shortest here: amix=duration=first already ends the audio with the film, and -shortest
    # would instead trim the picture back to whichever stream finished first, losing the last frames.
    if a.duck:
        # sidechain the bed to the film's own sound, so a stage's gunfire is never buried
        flt = (bed + ";[bed][0:a]sidechaincompress=threshold=0.05:ratio=6:attack=15:release=400[duck];"
               "[0:a][duck]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        flt = bed + ";[0:a][bed]amix=inputs=2:duration=first:normalize=0[a]"
    _run([ffmpeg_exe(), "-y", "-v", "error", "-i", video, "-stream_loop", "-1", "-i", a.path,
          "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
          "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CH),
          "-movflags", "+faststart", out_path], "adding the music")
    return out_path


def export_match(match: Match, out_path: str,
                 progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None) -> str:
    """The whole film. Raises with something the user can act on if a part is missing."""
    entries = match.ordered()
    if not entries:
        raise RuntimeError("Nothing to export: tick at least one stage or clip.")
    missing = [e for e in entries if not e.exists(match.base_dir)]
    if missing:
        names = ", ".join(e.display() for e in missing[:3])
        more = f" and {len(missing) - 3} more" if len(missing) > 3 else ""
        raise RuntimeError(f"These are ticked but their files are missing: {names}{more}. "
                           f"Relink or untick them first.")

    tmp = tempfile.mkdtemp(prefix="ipsc-match-")
    parts: List[str] = []
    steps = len(entries) + (1 if match.intro.enabled else 0) + 1
    done = 0

    def step(frac: float, msg: str):
        if progress:
            progress(min(0.99, (done + frac) / steps), msg)

    try:
        if match.intro.enabled:
            step(0.0, "Making the title card")
            parts.append(render_intro(match, os.path.join(tmp, "000-intro.mp4")))
            done += 1
        for i, e in enumerate(entries):
            if cancel and cancel():
                raise RuntimeError("Export cancelled")
            name = e.display()
            out = os.path.join(tmp, f"{i + 1:03d}.mp4")
            if e.kind == KIND_STAGE:
                step(0.0, f"Rendering {name}")
                render_stage(e, match, out, progress=lambda f, m, _n=name: step(f, f"{_n}: {m}"),
                             cancel=cancel)
            else:
                step(0.0, f"Preparing {name}")
                render_clip(e, match, out)
            parts.append(out)
            done += 1
        step(0.0, "Joining everything together")
        joined = os.path.join(tmp, "joined.mp4")
        concat(parts, joined)
        if match.audio.path and os.path.exists(match.audio.path):
            step(0.5, "Adding the music")
            add_bed(joined, match, out_path)
        else:
            shutil.move(joined, out_path)
        if progress:
            progress(1.0, "Done")
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
