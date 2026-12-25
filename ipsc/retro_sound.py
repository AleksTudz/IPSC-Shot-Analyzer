"""The tune and the effects, the way a sound card of the time played them.

Each note is two voices of two operators, set up by the game's own list of instruments: one sine
bends the phase of another, and both fade by their own envelope.
"""
from __future__ import annotations

import struct
import threading
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import retro_wad as W

SR = 44100
MULT = (0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 12, 12, 15, 15)
FEED = (0, np.pi / 16, np.pi / 8, np.pi / 4, np.pi / 2, np.pi, 2 * np.pi, 4 * np.pi)
N = 1024                                    # points in one turn of a wave
STEPS = 24                                  # strengths of feedback the shapes are worked out for


@lru_cache(maxsize=1)
def _instruments():
    b, _ = W.lump("GENMIDI")
    out = []
    for i in range(175):
        at = 8 + 36 * i
        flags, tune, fixed = struct.unpack("<HBB", b[at:at + 4])
        voices = []
        for v in range(2):
            q = b[at + 4 + 16 * v:at + 20 + 16 * v]
            voices.append((q[0:6], q[6], q[7:13], struct.unpack("<h", q[14:16])[0]))
        out.append((flags, tune, fixed, voices))
    return out


@lru_cache(maxsize=1)
def _waves() -> np.ndarray:
    s = np.sin(2 * np.pi * np.arange(N) / N)
    quarter = np.where(np.arange(N) % (N // 2) < N // 4, np.abs(s), 0)
    return np.stack([s, np.maximum(s, 0), np.abs(s), quarter]).astype(np.float32)


@lru_cache(maxsize=4)
def _fed(shape: int) -> np.ndarray:
    """A wave that bends its own phase, for STEPS strengths up to the strongest."""
    wave, beta = _waves()[shape], (np.arange(STEPS) / (STEPS - 1)) ** 2 * FEED[-1]
    a = b = np.zeros(STEPS)
    out = np.zeros((STEPS, N), np.float32)
    for k in range(3 * N):
        at = (k + beta * (a + b) / 2 * N / (2 * np.pi)).astype(int) % N
        a, b = wave[at], a
        out[:, k % N] = a
    return out


def _fade(op, octave: int, held: int, n: int) -> np.ndarray:
    """How loud an operator is at every sample, 0..1."""
    flags, ad, sr = op[0], op[1], op[2]
    key = octave * 2 if flags & 16 else octave // 2
    rate = lambda r: min(15.0, r + key / 4.0) if r else 0.0
    t = np.arange(n, dtype=np.float32) / SR
    a = rate(ad >> 4)
    up = 0.0 if a >= 14.8 else 2.826 / 2 ** (a - 1) if a else 1e6
    fall = lambda r: 96.0 / (39.28 / 2 ** (r - 1)) if r else 0.0              # dB a second
    low = 93.0 if sr >> 4 == 15 else 3.0 * (sr >> 4)
    drop = np.minimum(np.maximum(0, t - up) * fall(rate(ad & 15)), low)
    out_rate = fall(rate(sr & 15))
    if not flags & 32 and fall(rate(ad & 15)):                                # does not hold: fades on by itself
        drop += np.maximum(0, t - up - low / max(1e-6, fall(rate(ad & 15)))) * out_rate
    drop += np.maximum(0, t - held / SR) * max(out_rate, 6.0)
    env = 10 ** (-drop / 20)
    if up:
        env *= np.minimum(1, t / up)
    return env


@lru_cache(maxsize=4096)
def _tone(inst: int, note: int, held: int, bend: int) -> np.ndarray:
    flags, tune, fixed, voices = _instruments()[inst]
    n = held + int(0.35 * SR)
    out = np.zeros(n, np.float32)
    t = np.arange(n, dtype=np.float64) / SR
    for v, (mod, feed, car, shift) in enumerate(voices):
        if v and not flags & 4:
            break
        key = fixed if flags & 1 else note + shift
        while key < 0:
            key += 12
        while key > 95:
            key -= 12
        f = 440 * 2 ** ((key - 57 + bend / 16.0 + ((tune - 128) / 64.0 if v else 0)) / 12)
        octave = max(0, min(7, key // 12))       # the driver counted an octave higher than MIDI does

        def level(op):
            soft = {0: 0.0, 1: 3.0, 2: 1.5, 3: 6.0}[op[4] >> 6] * max(0, octave - 2)
            return 10 ** (-(0.75 * (op[5] & 63) + soft) / 20)
        turn = lambda op: t * f * MULT[op[0] & 15] * N
        a = _fade(mod, octave, held, n) * level(mod)
        beta = FEED[(feed >> 1) & 7] * a
        row = np.clip(np.round(np.sqrt(beta / FEED[-1]) * (STEPS - 1)), 0, STEPS - 1).astype(np.int32)
        m = _fed(mod[3] & 3)[row, turn(mod).astype(np.int64) % N] * a
        c = _fade(car, octave, held, n) * level(car)
        if feed & 1:
            out += (_waves()[car[3] & 3][turn(car).astype(np.int64) % N] * c + m).astype(np.float32)
        else:
            out += (_waves()[car[3] & 3][(turn(car) + m * 2 * N).astype(np.int64) % N] * c).astype(np.float32)
    k = min(n, 400)
    out[-k:] *= np.linspace(1, 0, k)
    return out


def tune(name: str, seconds: float) -> np.ndarray:
    """So much of a tune, over and over if it is shorter: (n, 2) float."""
    notes, length = W.music(name)
    total = int(seconds * SR)
    out = np.zeros((total + SR, 2), np.float32)
    lap = 0.0
    while lap < seconds and length > 0.5:
        for s, d, inst, note, loud, pan, bend in notes:
            at = int((lap + s) * SR)
            if at >= total:
                break
            held = max(1, int(round(min(d, 6.0) * 50))) * SR // 50
            a = _tone(inst, note, held, int(round(bend * 16)))
            a = a[:len(out) - at] * loud
            out[at:at + len(a), 0] += a * min(1.0, 2 - 2 * pan)
            out[at:at + len(a), 1] += a * min(1.0, 2 * pan)
        lap += length
    # Half of these waves sit to one side of zero. The card never let that through,
    # and was not much of a hi-fi at the other end either.
    n = 2 ** int(np.ceil(np.log2(len(out) + 1)))
    f = np.fft.rfftfreq(n, 1 / SR)
    low = (f / 35.0) ** 2 / (1 + (f / 35.0) ** 2) / (1 + (f / 9000.0) ** 4)
    for c in range(2):
        out[:, c] = np.fft.irfft(np.fft.rfft(out[:, c], n) * low, n)[:len(out)]
    return out[:total]


@lru_cache(maxsize=64)
def _effect(name: str) -> np.ndarray:
    a, rate = W.sound(name)
    if not len(a):
        return a
    return np.interp(np.arange(0, len(a), rate / SR), np.arange(len(a)), a).astype(np.float32)


def mix(seconds: float, parts: Sequence[Tuple[float, float, str, float]],
        effects: Sequence[Tuple[float, str, float]]) -> np.ndarray:
    """Tunes as (from, to, name, loudness) and effects as (when, name, loudness): (n, 2) float."""
    total = max(1, int(seconds * SR))
    out = np.zeros((total, 2), np.float32)
    for a, b, name, loud in parts:
        a, b = max(0.0, a), min(seconds, b)
        if b - a < 0.1:
            continue
        s = tune(name, b - a)
        top = float(np.percentile(np.abs(s), 99.7)) or 1.0
        s = s / top * 0.6 * loud
        k = min(len(s), SR // 4)
        s[-k:] *= np.linspace(1, 0, k)[:, None]
        at = int(a * SR)
        s = s[:total - at]
        out[at:at + len(s)] += s
    for t, name, loud in effects:
        a, at = _effect(name), int(t * SR)
        if at < 0:
            a, at = a[-at:], 0
        a = a[:max(0, total - at)]
        out[at:at + len(a)] += (a * loud)[:, None]
    return np.clip(out, -1, 1)


# --- while editing: the film's own sound with this on top --------------------------------
_ready: Dict[tuple, Optional[np.ndarray]] = {}


def over(film: np.ndarray, rate: int, key: tuple, plan) -> Optional[np.ndarray]:
    """The film's sound with tune and effects mixed in, or None until that is ready."""
    key = (*key, rate, len(film))
    if key not in _ready:
        _ready.clear()
        _ready[key] = None

        def work():
            seconds = len(film) / rate
            a = mix(seconds, *plan(seconds))
            t = np.arange(len(film)) * SR / rate
            b = np.stack([np.interp(t, np.arange(len(a)), a[:, c]) for c in range(2)], 1)
            whole = film.astype(np.float32)
            if whole.ndim == 1:
                whole = whole[:, None]
            top = 32767.0 if np.issubdtype(film.dtype, np.integer) else 1.0
            whole = whole + (b if whole.shape[1] == 2 else b.mean(1, keepdims=True)) * top
            _ready[key] = np.clip(whole, -top, top).astype(film.dtype).reshape(film.shape)
        threading.Thread(target=work, daemon=True).start()
    return _ready.get(key)
