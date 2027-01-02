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

import numpy as np

from .i18n import tr as _tr
from . import applog, outputs, transitions, vertical, waveform

from .match import KIND_CLIP, KIND_STAGE, Entry, Match, title_card
from .export import export_video, has_audio
from .media import _popen_kwargs, ffmpeg_exe, probe
from .models import Project

AUDIO_RATE, AUDIO_CH, AUDIO_KBPS = 48000, 2, 128


def _run(cmd: List[str], what: str) -> None:
    p = subprocess.run(cmd, capture_output=True, **_popen_kwargs())
    if p.returncode != 0:
        err = p.stderr.decode("utf8", "ignore").strip().splitlines()
        raise RuntimeError(_tr("{0} failed: {1}", what, err[-1] if err else _tr('ffmpeg gave no reason')))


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
        applog.quiet("the length of a stage couldn't be worked out")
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
                 cancel: Optional[Callable[[], bool]] = None, post=None, fades: str = "") -> str:
    """One stage, rendered with the match's output settings rather than its own."""
    path = entry.abs_path(match.base_dir)
    with open(path, encoding="utf-8") as f:
        pr = Project.from_json(f.read())
    pr.export.preset = match.export.preset or "youtube"
    if entry.result:
        pr.export.end_show = False
    w, h, fps = spec_for(match)
    # the match decides the shape; everything else about the stage is left alone
    pr.export.max_height = h if getattr(match.export, "aspect", "") != "9:16" else 0
    pr.export.aspect = getattr(match.export, "aspect", "")
    pr.export.max_fps = int(fps)
    pr.export.size_mode = outputs.MODE_QUALITY
    pr.export.crf = int(match.export.crf or 20)
    # fps is pinned, not capped: a 24 fps stage beside a 30 fps title card cannot be joined by
    # copying streams, and the join produces a file that stops at the first boundary
    gain = float(entry.gain) * _level(match.audio, "clips")
    if abs(gain - 1.0) < 1e-6 and not fades:
        export_video(pr, out_path, progress=progress, cancel=cancel, force_audio=True, force_fps=fps,
                     allow_gpu=False, post=post)
        return out_path
    raw = out_path + ".raw.mp4"
    export_video(pr, raw, progress=progress, cancel=cancel, force_audio=True, force_fps=fps,
                     allow_gpu=False, post=post)
    try:
        apply_gain(raw, gain, out_path, fades)
    finally:
        try:
            os.remove(raw)
        except OSError:
            pass
    return out_path


def _vol(gain: float) -> str:
    return f"volume={max(0.0, float(gain)):.3f}"


def _level(obj, name: str, default: float = 1.0) -> float:
    """A sound level off a settings object, where zero means zero.

    Written out rather than `getattr(...) or default` because a level of 0.0 is falsy:
    that idiom turns "silent" into "full volume", which is the one answer the slider
    must never give.
    """
    v = getattr(obj, name, None)
    if v is None:
        return float(default)
    try:
        return max(0.0, float(v))
    except (TypeError, ValueError):
        return float(default)


def apply_gain(path: str, gain: float, out_path: str, fades: str = "") -> str:
    """Change a finished part's sound level without touching its picture.

    The video is copied, so this costs an audio re-encode and nothing else - which is why a stage
    can have its level set without being rendered again.
    """
    _run([ffmpeg_exe(), "-y", "-v", "error", "-i", path, "-c:v", "copy", "-af", _vol(gain) + (fades and "," + fades),
          "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CH),
          "-movflags", "+faststart", out_path], _tr("setting the sound level"))
    return out_path


def render_clip(entry: Entry, match: Match, out_path: str, post=None, fades: str = "") -> str:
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
    vol = _vol(float(entry.gain) * _level(match.audio, "clips")) + (fades and "," + fades)
    what = _tr("preparing “{0}”", entry.label or entry.title)
    tail = _encode_args(int(match.export.crf or 20)) + ["-shortest", "-movflags", "+faststart", out_path]
    sound = ["-filter_complex", f"[0:a]{vol},aresample={AUDIO_RATE}[a]", "-map", "[a]"] if has_audio(src) else ["-map", "1:a"]
    if post is None:
        if has_audio(src):
            cmd += ["-filter_complex", f"[0:v]{vf}[v];[0:a]{vol},aresample={AUDIO_RATE}[a]", "-map", "[v]", "-map", "[a]"]
        else:
            cmd += ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a"]
        _run(cmd + tail, what)
        return out_path
    # through here a picture at a time, for the transitions at its ends
    size = w * h * 3
    take = cmd[:1] + ["-v", "error"] + cmd[4:cmd.index("-f")] + ["-vf", vf, "-an", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    give = cmd + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-map", "2:v"] + sound + tail
    # the picture first, as in every other part: the parts are joined stream by stream, in order
    with tempfile.TemporaryFile() as said:
        a = subprocess.Popen(take, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_popen_kwargs())
        b = subprocess.Popen(give, stdin=subprocess.PIPE, stderr=said, **_popen_kwargs())
        try:
            n = 0
            while True:
                raw = a.stdout.read(size)
                if len(raw) < size:
                    break
                b.stdin.write(memoryview(np.ascontiguousarray(post(np.frombuffer(raw, np.uint8).reshape(h, w, 3), n / fps))))
                n += 1
            b.stdin.close()
            if b.wait() != 0:
                raise OSError("encoder")
        except OSError:
            b.wait()
            said.seek(0)
            err = said.read().decode("utf8", "ignore").strip().splitlines()
            raise RuntimeError(_tr("{0} failed: {1}", what, err[-1] if err else _tr("ffmpeg gave no reason"))) from None
        finally:
            for q in (a, b):
                if q.poll() is None:
                    q.kill()
                q.wait()
            a.stdout.close()
    return out_path


def render_intro(match: Match, out_path: str, card=None, back=None, post=None) -> str:
    """The title card, drawn by the same renderer the preview uses, frame by frame. Or the card that introduces a
    stage, over a picture from it."""
    card = card or title_card(match)
    from .intro_card import render
    from .overlay import qimage_to_rgb

    w, h, fps = spec_for(match)
    secs = max(0.5, float(card.seconds or 4.0))
    total = max(1, int(round(secs * fps)))

    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-",
           "-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += _encode_args(int(match.export.crf or 20)) + ["-shortest", "-movflags", "+faststart", out_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **_popen_kwargs())
    try:
        for k in range(total):
            rgb = qimage_to_rgb(render(card, w, h, k / max(1, total - 1), back=back))
            proc.stdin.write((post(rgb, k / fps) if post else rgb).tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode("utf8", "ignore")
        if proc.wait() != 0:
            raise RuntimeError(_tr("rendering the title card failed: {0}", err.strip().splitlines()[-1:]))
    finally:
        if proc.poll() is None:
            proc.kill()
    return out_path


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
        raise RuntimeError(_tr("Nothing to export: no entries are ticked."))
    shapes = {p: shape_of(p) for p in parts}
    first = shapes[parts[0]]
    odd = [p for p in parts if shapes[p] != first]
    if odd:
        got = ", ".join(f"{os.path.basename(p)} {shapes[p][0]}x{shapes[p][1]} @ {shapes[p][2]}" for p in odd)
        raise RuntimeError(
            _tr("The parts of this match do not match each other, so they cannot be joined without "
                "re-encoding: expected {0}x{1} @ {2} fps, but got {3}. This is a bug - please report it with "
                "the stage files.", first[0], first[1], first[2], got))
    lst = out_path + ".parts.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '" + os.path.abspath(p).replace("'", "'\\''") + "'\n")
    try:
        _run([ffmpeg_exe(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst,
              "-c", "copy", "-movflags", "+faststart", out_path], _tr("joining the clips"))
    finally:
        try:
            os.remove(lst)
        except OSError:
            pass
    return out_path


def add_bed(video: str, match: Match, out_path: str) -> str:
    """Lay music under the film, where the timeline says it goes.

    The music has a position and two edges of its own, so this is not simply "play the
    track from the top".  A trimmed region is cut out first rather than trimmed in the
    filter graph, because looping a trimmed region in one graph needs the region's
    length in samples; cutting it to a file costs one fast pass and keeps the rest of
    this readable.
    """
    a = match.audio
    gain = max(0.0, min(1.0, _level(a, "gain", 0.35)))
    dur = float(probe(video).duration or 0.0)
    start = max(0.0, float(getattr(a, "start", 0.0) or 0.0))
    if start >= dur - 0.05:
        # Placed past the end of the film there is nothing to lay music under, so the film
        # passes through. It still has to arrive at out_path: the caller goes on to use that
        # path whatever happens here, and handing back a different one leaves it with nothing.
        if os.path.abspath(video) != os.path.abspath(out_path):
            shutil.copyfile(video, out_path)
        return out_path
    ti = max(0.0, float(getattr(a, "trim_in", 0.0) or 0.0))
    to = max(0.0, float(getattr(a, "trim_out", 0.0) or 0.0))
    loop = bool(getattr(a, "loop", True))

    src, cut = a.path, ""
    if ti > 0.05 or to > 0.05:
        full = waveform.seconds(a.path)   # the same length the timeline draws
        keep = max(0.1, full - ti - to) if full > 0 else 0.0
        if keep > 0.05:
            fd, cut = tempfile.mkstemp(prefix="ipsc-bed-", suffix=".wav")
            os.close(fd)        # ffmpeg writes the path; an open handle blocks it on Windows
            _run([ffmpeg_exe(), "-y", "-v", "error", "-ss", f"{ti:.3f}", "-t", f"{keep:.3f}",
                  "-i", a.path, "-vn", "-c:a", "pcm_s16le", cut], _tr("cutting the music"))
            src = cut

    try:
        bed_len = max(0.1, dur - start)
        if not loop:
            have = waveform.seconds(src)
            if have > 0:
                bed_len = min(bed_len, have)
        fi = max(0.0, min(float(a.fade_in or 0.0), bed_len))
        fo = max(0.0, min(float(a.fade_out or 0.0), bed_len))
        chain = [f"volume={gain:.3f}"]
        if fi > 0.01:
            chain.append(f"afade=t=in:st=0:d={fi:.2f}")
        if fo > 0.01:
            chain.append(f"afade=t=out:st={max(0.0, bed_len - fo):.2f}:d={fo:.2f}")
        # No atrim bounding the bed: amix=duration=first below already ends the mix with
        # the film, and cutting the bed's stream short instead makes sidechaincompress emit
        # NaN at the boundary, which the encoder refuses outright. bed_len is used only to
        # place the fade-out.
        if start > 0.01:
            chain.append(f"adelay={int(round(start * 1000))}:all=1")
        bed = "[1:a]" + ",".join(chain) + "[bed]"

        # No -shortest here: amix=duration=first already ends the audio with the film, and
        # -shortest would instead trim the picture back to whichever stream finished first,
        # losing the last frames.
        if a.duck:
            # sidechain the bed to the film's own sound, so a stage's gunfire is never buried
            flt = (bed + ";[bed][0:a]sidechaincompress=threshold=0.05:ratio=6:attack=15:release=400[duck];"
                   "[0:a][duck]amix=inputs=2:duration=first:normalize=0[a]")
        else:
            flt = bed + ";[0:a][bed]amix=inputs=2:duration=first:normalize=0[a]"
        cmd = [ffmpeg_exe(), "-y", "-v", "error", "-i", video]
        if loop:
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", src, "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                "-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CH),
                "-movflags", "+faststart", out_path]
        _run(cmd, _tr("adding the music"))
    finally:
        if cut and os.path.exists(cut):
            try:
                os.remove(cut)
            except OSError:
                pass
    return out_path


class Joiner:
    """Works out, for each part of the film, what its transitions do to its pictures and its sound."""

    def __init__(self, match: Match):
        from .match_preview import Preview, Timeline, forget
        forget()
        self.m = match
        self.w, self.h, _fps = spec_for(match)
        self.upright = getattr(match.export, "aspect", "") == "9:16"
        self.tl = Timeline(match)
        self.pv = Preview(match, height=self.h if not self.upright else 1080, upright=self.upright)

    def close(self):
        self.pv.close()

    def _shape(self, frame, w, h):
        from .match_preview import fitted
        if self.upright and frame.shape[1] > frame.shape[0]:
            return vertical.to_vertical(frame, w, h)
        return fitted(frame, w, h)

    def _part(self, i: int, last: bool):
        """A neighbour's first or last picture (RGB), in the film's shape."""
        s = self.tl.slots[i]
        if s.kind == KIND_CLIP and self.upright:                   # a clip is fitted, not laid over a blur
            from .match_preview import fitted
            got = self.pv.edge(self.tl, i, last, self.w, self.h, fitted)
        else:
            got = self.pv.edge(self.tl, i, last, self.w, self.h, self._shape)
        return None if got is None else np.ascontiguousarray(got[:, :, ::-1])

    def post(self, i: int):
        """What is done to the pictures of part i, or None when it has no transition."""
        tl, s = self.tl, self.tl.slots[i]
        tail = tl.close_s if i == len(tl.slots) - 1 else tl.slots[i + 1].half if tl.slots[i + 1].join is not None else 0.0
        if s.join is None and tail <= 0:
            return None
        others = {}

        def run(rgb, t):
            said = tl.mixing(i, min(t, s.length - 1e-3))
            if said is None:
                return rgb
            j, k, side = said
            if side not in others:
                there = 0 <= i + side < len(tl.slots)
                got = self._part(i + side, side < 0) if there else None
                others[side] = got if got is not None else transitions.solid(self.w, self.h, "#000000" if not there else j.color)
            o = others[side]
            if o.shape != rgb.shape:
                o = others[side] = self._shape(o, rgb.shape[1], rgb.shape[0])
            return transitions.mix(o, rgb, j, k) if side < 0 else transitions.mix(rgb, o, j, k)
        return run

    def fades(self, i: int) -> str:
        """The same for its sound, as ffmpeg filters."""
        tl, s, out = self.tl, self.tl.slots[i], []
        if s.join is not None and s.join.sound:
            out.append(f"afade=t=in:st=0:d={s.half:.3f}")
        last = i == len(tl.slots) - 1
        j = self.m.closing if last else tl.slots[i + 1].join
        d = tl.close_s if last else tl.slots[i + 1].half
        if j is not None and j.on() and j.sound and d > 0:
            out.append(f"afade=t=out:st={max(0.0, s.length - d):.3f}:d={d:.3f}")
        return ",".join(out)


def export_match(match: Match, out_path: str,
                 progress: Optional[Callable[[float, str], None]] = None,
                 cancel: Optional[Callable[[], bool]] = None) -> str:
    """The whole film. Raises with something the user can act on if a part is missing."""
    entries = match.ordered()
    if not entries:
        raise RuntimeError(_tr("Nothing to export: tick at least one stage or clip."))
    missing = [e for e in entries if not e.exists(match.base_dir)]
    if missing:
        names = ", ".join(e.display() for e in missing[:3])
        more = _tr(" and {0} more", len(missing) - 3) if len(missing) > 3 else ""
        raise RuntimeError(_tr("These are ticked but their files are missing: {0}{1}. Relink or untick them "
                               "first.", names, more))

    tmp = tempfile.mkdtemp(prefix="ipsc-match-")
    parts: List[str] = []
    joiner = Joiner(match)
    slots = joiner.tl.slots
    steps = len(slots) + 1
    done = 0

    def step(frac: float, msg: str):
        if progress:
            progress(min(0.99, (done + frac) / steps), msg)

    try:
        for i, s in enumerate(slots):
            if cancel and cancel():
                raise RuntimeError(_tr("Export cancelled"))
            e, out = s.entry, os.path.join(tmp, f"{i:03d}.mp4")
            post, fades = joiner.post(i), joiner.fades(i)
            if s.kind == "intro":
                step(0.0, _tr("Making the title card"))
                render_intro(match, out, post=post)
            elif s.kind == "card":
                step(0.0, _tr("Making the card for {0}", s.owner.display()))
                render_intro(match, out, joiner.pv.card(s.owner), joiner.pv.behind(s.owner), post)
            elif e.kind == KIND_STAGE:
                name = e.display()
                step(0.0, _tr("Rendering {0}", name))
                render_stage(e, match, out, progress=lambda f, m, _n=name: step(f, f"{_n}: {m}"),
                             cancel=cancel, post=post, fades=fades)
            else:
                step(0.0, _tr("Preparing {0}", e.display()))
                render_clip(e, match, out, post, fades)
            parts.append(out)
            done += 1
        step(0.0, _tr("Joining everything together"))
        joined = os.path.join(tmp, "joined.mp4")
        concat(parts, joined)
        master = _level(match.audio, "master")
        if match.audio.path and os.path.exists(match.audio.path):
            step(0.5, _tr("Adding the music"))
            mixed = os.path.join(tmp, "mixed.mp4") if abs(master - 1.0) > 1e-6 else out_path
            add_bed(joined, match, mixed)
            joined = mixed
        if abs(master - 1.0) > 1e-6:
            step(0.8, _tr("Setting the output level"))
            apply_gain(joined, master, out_path)   # audio only; the picture is copied untouched
        elif joined != out_path:
            shutil.move(joined, out_path)
        if progress:
            progress(1.0, _tr("Done"))
        return out_path
    finally:
        joiner.close()
        shutil.rmtree(tmp, ignore_errors=True)
