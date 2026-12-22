"""The film's sound, built once so the preview can play it.

The picture in the preview is rendered frame by frame on demand, but sound cannot be
produced that way: an audio device wants a steady stream, and anything late is a click.
So the whole film's audio is mixed into one buffer up front --- cheap, because no video
is touched --- and playback is then a read at an offset.

It is placed against exactly the offsets the timeline draws, taken from the same lengths,
rather than by playing each source in turn and hoping.  That is what keeps the sound on
the gunshot rather than a third of a second after it.
"""
from __future__ import annotations

import os
import subprocess
from typing import Callable, List, Optional, Tuple

import numpy as np

from .match import KIND_CLIP, KIND_STAGE, Match
from .media import ffmpeg_exe
from .models import Project

RATE = 44100
CH = 2
_PEAK = 32767


def _decode(path: str, start: float, length: float) -> np.ndarray:
    """A slice of a file's sound as (n, 2) int16. Silence when there is none to be had."""
    if not path or not os.path.exists(path) or length <= 0:
        return np.zeros((0, CH), dtype=np.int16)
    cmd = [ffmpeg_exe(), "-v", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-t", f"{length:.3f}", "-i", path, "-vn", "-ac", str(CH), "-ar", str(RATE),
            "-f", "s16le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    except (OSError, subprocess.SubprocessError):
        return np.zeros((0, CH), dtype=np.int16)
    if not raw:
        return np.zeros((0, CH), dtype=np.int16)
    a = np.frombuffer(raw, dtype="<i2")
    return a[:len(a) - len(a) % CH].reshape(-1, CH)


def stage_span(path: str) -> Tuple[str, float]:
    """(video, where the stage's part starts in it) --- the window the film shows."""
    try:
        with open(path, encoding="utf-8") as f:
            pr = Project.from_json(f.read())
        from .media import probe
        from .overlay import Composer
        tracks = pr.tracks[:2 if pr.mode == "sbs" else 1]
        lo, _act, _hi = Composer(pr, [probe(t.video_path) for t in tracks]).tau_range()
        return tracks[0].video_path, max(0.0, lo)
    except Exception:
        return "", 0.0


def _place(out: np.ndarray, part: np.ndarray, at: int, gain: float) -> None:
    if len(part) == 0 or gain <= 0:
        return
    a = max(0, at)
    b = min(len(out), a + len(part))
    if b <= a:
        return
    out[a:b] += (part[:b - a].astype(np.int32) * gain).astype(np.int32)


def signature(match: Match, timeline) -> tuple:
    """What the mix depends on. Anything else changing must not force a rebuild."""
    a = match.audio
    return (round(timeline.total, 3),
            tuple((s.kind, s.label, round(s.start, 3), round(s.length, 3),
                   float(getattr(s.entry, "gain", 1.0)) if s.entry is not None else 0.0)
                  for s in timeline.slots),
            a.path, round(float(a.gain), 4), round(float(a.clips), 4),
            round(float(a.master), 4), round(float(a.start), 3),
            round(float(a.trim_in), 3), round(float(a.trim_out), 3), bool(a.loop),
            round(float(a.fade_in), 3), round(float(a.fade_out), 3))


def build(match: Match, timeline, progress: Optional[Callable[[float, str], None]] = None) -> np.ndarray:
    """Mix the whole film's sound into one (n, 2) int16 buffer.

    Mixing happens in int32 so that overlapping sound adds without wrapping round; it is
    clipped to int16 once at the end, which is what an over-driven mix should do.
    """
    a = match.audio
    total = max(0.0, float(timeline.total))
    n = int(total * RATE)
    if n <= 0:
        return np.zeros((0, CH), dtype=np.int16)
    acc = np.zeros((n, CH), dtype=np.int32)
    clips = max(0.0, float(a.clips if a.clips is not None else 1.0))

    slots = list(timeline.slots)
    for i, s in enumerate(slots):
        if progress:
            progress(i / max(1, len(slots)) * 0.8, "Mixing the sound")
        if s.entry is None:
            continue                            # the title card is silent
        gain = clips * max(0.0, float(getattr(s.entry, "gain", 1.0)))
        if gain <= 0:
            continue
        if s.entry.kind == KIND_STAGE:
            src, off = stage_span(s.entry.abs_path(match.base_dir))
        else:
            src = s.entry.abs_path(match.base_dir)
            off = s.entry.span()[0]
        _place(acc, _decode(src, off, s.length), int(s.start * RATE), gain)

    if a.path and os.path.exists(a.path):
        if progress:
            progress(0.85, "Adding the music")
        _place(acc, _music(a, total), int(max(0.0, float(a.start)) * RATE),
               max(0.0, min(1.0, float(a.gain))))

    master = max(0.0, float(a.master if a.master is not None else 1.0))
    if abs(master - 1.0) > 1e-6:
        acc = (acc * master).astype(np.int32)
    if progress:
        progress(1.0, "Ready")
    return np.clip(acc, -_PEAK, _PEAK).astype(np.int16)


def _music(a, total: float) -> np.ndarray:
    """The kept part of the track, repeated if asked, faded, long enough to reach the end."""
    want = max(0.0, total - max(0.0, float(a.start)))
    if want <= 0:
        return np.zeros((0, CH), dtype=np.int16)
    ti, to = max(0.0, float(a.trim_in)), max(0.0, float(a.trim_out))
    from . import waveform
    full = waveform.seconds(a.path)
    keep = max(0.0, full - ti - to) if full > 0 else want
    if keep <= 0.01:
        return np.zeros((0, CH), dtype=np.int16)
    part = _decode(a.path, ti, keep)
    if len(part) == 0:
        return part
    need = int(want * RATE)
    if a.loop and len(part) < need:
        part = np.tile(part, (int(np.ceil(need / len(part))), 1))
    part = part[:need]

    fi, fo = float(a.fade_in or 0.0), float(a.fade_out or 0.0)
    if fi > 0.01 or fo > 0.01:
        part = part.copy()      # decoded buffers are read-only views; fading writes into them
        if fi > 0.01:
            k = min(len(part), int(fi * RATE))
            if k > 1:
                part[:k] = (part[:k] * np.linspace(0.0, 1.0, k)[:, None]).astype(np.int16)
        if fo > 0.01:
            k = min(len(part), int(fo * RATE))
            if k > 1:
                part[-k:] = (part[-k:] * np.linspace(1.0, 0.0, k)[:, None]).astype(np.int16)
    return part


class Player:
    """Plays a built buffer from a given second. Silent, not broken, with no sound device.

    A machine with no output device at all is a normal thing --- a build server, a locked
    down work laptop --- and the preview must still show pictures there, so every failure
    here is swallowed and reported through `problem`.
    """

    def __init__(self):
        self._stream = None
        self._buf: Optional[np.ndarray] = None
        self._pos = 0
        self.problem = ""

    @property
    def playing(self) -> bool:
        return self._stream is not None

    def start(self, buf: np.ndarray, at: float) -> bool:
        self.stop()
        if buf is None or len(buf) == 0:
            return False
        try:
            import sounddevice as sd
        except Exception as exc:                     # no portaudio, no device, no module
            self.problem = f"No sound output available ({exc.__class__.__name__})"
            return False
        self._buf = buf
        self._pos = max(0, min(len(buf) - 1, int(at * RATE)))

        def feed(outdata, frames, _time, _status):
            end = self._pos + frames
            chunk = self._buf[self._pos:end]
            if len(chunk) < frames:
                outdata[:len(chunk)] = chunk
                outdata[len(chunk):] = 0
                self._pos = len(self._buf)
                raise sd.CallbackStop
            outdata[:] = chunk
            self._pos = end

        try:
            self._stream = sd.OutputStream(samplerate=RATE, channels=CH, dtype="int16",
                                           callback=feed, blocksize=1024)
            self._stream.start()
            self.problem = ""
            return True
        except Exception as exc:
            self._stream = None
            self.problem = f"Could not open the sound device ({exc.__class__.__name__})"
            return False

    def stop(self):
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
