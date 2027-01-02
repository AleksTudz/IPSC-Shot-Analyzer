"""The shape of an audio file, for drawing it on the timeline.

Decoding a whole track every time the window repaints would be hopeless, so a file is
decoded once into a coarse magnitude envelope and kept.  The envelope is small --- a
five minute track is 60000 floats, a quarter of a megabyte --- and any pixel width is
served by bucketing it, so resizing the window costs nothing.
"""
from __future__ import annotations

import os
import subprocess
from typing import Dict, Tuple

import numpy as np

from . import applog
from .media import ffmpeg_exe

ENV_RATE = 200          # envelope samples per second
DECODE_RATE = 8000      # peaks survive this; decoding at 48 kHz buys nothing visible
_cache: Dict[Tuple[str, float, int], np.ndarray] = {}


def _key(path: str):
    st = os.stat(path)
    return (os.path.abspath(path), st.st_mtime, st.st_size)


def envelope(path: str) -> np.ndarray:
    """Magnitude per 1/ENV_RATE second, scaled so the loudest moment is 1.0.

    An empty array means the file has no audio, which is not an error: a clip filmed
    on a phone with the microphone off is perfectly normal and should simply draw flat.
    """
    if not path or not os.path.exists(path):
        return np.zeros(0, dtype=np.float32)
    try:
        k = _key(path)
    except OSError:
        return np.zeros(0, dtype=np.float32)
    if k in _cache:
        return _cache[k]
    cmd = [ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-ac", "1",
           "-ar", str(DECODE_RATE), "-f", "f32le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    except (OSError, subprocess.SubprocessError):
        applog.quiet("the sound curve couldn't be read")
        raw = b""
    if not raw:
        env = np.zeros(0, dtype=np.float32)
        _cache[k] = env
        return env
    pcm = np.frombuffer(raw, dtype="<f4")
    step = DECODE_RATE // ENV_RATE
    n = len(pcm) // step
    if n == 0:
        env = np.zeros(0, dtype=np.float32)
    else:
        env = np.abs(pcm[:n * step].reshape(n, step)).max(axis=1).astype(np.float32)
        peak = float(env.max())
        if peak > 1e-6:
            env /= peak            # draw the shape, not the recording level
    _cache[k] = env
    return env


def seconds(path: str) -> float:
    """How long the audio runs, from the envelope, so it always agrees with the drawing."""
    return len(envelope(path)) / float(ENV_RATE)


def buckets(env: np.ndarray, n: int, start: float = 0.0, length: float = 0.0) -> np.ndarray:
    """Reduce a slice of the envelope to n columns, keeping the loudest point in each.

    Keeping the maximum rather than the mean matters for gunfire: a shot is a few
    milliseconds, and averaging would flatten the very thing you are looking for.
    """
    if n <= 0 or len(env) == 0:
        return np.zeros(max(0, n), dtype=np.float32)
    a = max(0, int(round(start * ENV_RATE)))
    b = len(env) if length <= 0 else min(len(env), a + int(round(length * ENV_RATE)))
    part = env[a:b]
    if len(part) == 0:
        return np.zeros(n, dtype=np.float32)
    if len(part) < n:                       # zoomed past one envelope sample per column
        idx = np.minimum((np.arange(n) * len(part)) // n, len(part) - 1)
        return part[idx]
    edges = (np.arange(n + 1) * len(part)) // n
    return np.array([part[edges[i]:max(edges[i] + 1, edges[i + 1])].max()
                     for i in range(n)], dtype=np.float32)


def forget(path: str = "") -> None:
    if not path:
        _cache.clear()
        return
    try:
        _cache.pop(_key(path), None)
    except OSError:
        applog.quiet("the sound curve couldn't be kept")
