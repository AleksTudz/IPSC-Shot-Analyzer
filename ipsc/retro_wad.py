"""Pictures, sounds and music out of an old game's data file (a WAD)."""
from __future__ import annotations

import glob
import os
import struct
import sys
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OWN = os.path.join(HERE, "retro_data", "base.wad")          # from Freedoom, see LICENSE.txt beside it
NAMES = ("doomu.wad", "doom.wad", "doom1.wad", "doom2.wad")


class Wad:
    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            self.raw = f.read()
        if self.raw[:4] not in (b"IWAD", b"PWAD"):
            raise ValueError("not a WAD")
        n, at = struct.unpack("<ii", self.raw[4:12])
        self.where: Dict[str, Tuple[int, int]] = {}
        for i in range(n):
            pos, size, name = struct.unpack("<ii8s", self.raw[at + 16 * i:at + 16 * i + 16])
            if size > 0:
                self.where[name.split(b"\0")[0].decode("latin1").upper()] = (pos, size)

    def lump(self, name: str) -> Optional[bytes]:
        at = self.where.get(name)
        return self.raw[at[0]:at[0] + at[1]] if at else None


def _places() -> List[str]:
    """Where a copy of the game the user owns is likely to be."""
    home = os.path.expanduser("~")
    out = [p for v in ("DOOMWADDIR",) for p in [os.environ.get(v)] if p]
    out += [p for p in os.environ.get("DOOMWADPATH", "").split(os.pathsep) if p]
    steam = []
    if sys.platform.startswith("win"):
        for d in {os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), "C:\\", "D:\\", "E:\\"} - {None}:
            steam += [os.path.join(d, "Steam", "steamapps", "common"), os.path.join(d, "SteamLibrary", "steamapps", "common")]
            out += [os.path.join(d, "GOG Galaxy", "Games"), os.path.join(d, "GOG Games")]
    elif sys.platform == "darwin":
        steam.append(os.path.join(home, "Library/Application Support/Steam/steamapps/common"))
        out.append(os.path.join(home, "Library/Application Support/gzdoom"))
    else:
        steam += [os.path.join(home, ".steam/steam/steamapps/common"), os.path.join(home, ".local/share/Steam/steamapps/common")]
        out += ["/usr/share/games/doom", "/usr/local/share/games/doom", os.path.join(home, ".local/share/games/doom")]
    out += [os.path.join(home, d) for d in ("Doom", "Documents", "Downloads")]
    out += [g for s in steam + [d for d in out if "GOG" in d] for g in glob.glob(os.path.join(s, "*[Dd][Oo][Oo][Mm]*"))]
    more = []
    for d in out:
        more += [os.path.join(d, s) for s in ("base", "rerelease", os.path.join("base", "doom2"), "DOOM", "doom")]
    return out + more


@lru_cache(maxsize=1)
def wads() -> Tuple[Wad, ...]:
    """The user's own game first, if there is one, and what comes with the app after it."""
    found = []
    for d in _places():
        try:
            here = {f.lower(): os.path.join(d, f) for f in os.listdir(d)}
        except OSError:
            continue
        for n in NAMES:
            if n in here:
                found.append((NAMES.index(n), here[n]))
    out = []
    for _, p in sorted(found)[:1]:
        try:
            w = Wad(p)
            if w.lump("PLAYPAL") and w.lump("STBAR"):
                out.append(w)
        except (OSError, ValueError, struct.error):
            pass
    return tuple(out) + (Wad(OWN),)


def lump(name: str) -> Tuple[bytes, Wad]:
    for w in wads():
        b = w.lump(name)
        if b:
            return b, w
    raise KeyError(name)


def has(name: str) -> bool:
    return any(name in w.where for w in wads())


@lru_cache(maxsize=32)
def palette(n: int = 0, path: str = "") -> np.ndarray:
    w = next((w for w in wads() if w.path == path), None) or wads()[0]
    b = w.lump("PLAYPAL") or wads()[-1].lump("PLAYPAL")
    n = n if len(b) >= 768 * (n + 1) else 0
    return np.frombuffer(b, np.uint8, 768, 768 * n).reshape(256, 3)


@lru_cache(maxsize=512)
def picture(name: str) -> Tuple[np.ndarray, int, int]:
    """(RGBA, left offset, top offset)."""
    b, w = lump(name)
    wide, high, left, top = struct.unpack("<HHhh", b[:8])
    out = np.zeros((high, wide, 4), np.uint8)
    pal = palette(0, w.path)
    for x, at in enumerate(struct.unpack(f"<{wide}I", b[8:8 + 4 * wide])):
        base = -1
        while b[at] != 255:
            y, n = b[at], b[at + 1]
            base = base + y if y <= base else y         # tall pictures count on from the last one
            px = np.frombuffer(b, np.uint8, n, at + 3)
            m = max(0, min(n, high - base))
            out[base:base + m, x, :3] = pal[px[:m]]
            out[base:base + m, x, 3] = 255
            at += n + 4
    return out, left, top


@lru_cache(maxsize=8)
def flat(name: str) -> np.ndarray:
    b, w = lump(name)
    return palette(0, w.path)[np.frombuffer(b, np.uint8, 4096).reshape(64, 64)]


@lru_cache(maxsize=64)
def sound(name: str) -> Tuple[np.ndarray, int]:
    """(mono float -1..1, samples a second)."""
    b, _ = lump(name)
    kind, rate, n = struct.unpack("<HHI", b[:8])
    if kind != 3:
        return np.zeros(0, np.float32), 11025
    a = np.frombuffer(b, np.uint8, min(n, len(b) - 8), 8)
    a = a[16:-16] if len(a) > 64 else a                 # padded at both ends
    return (a.astype(np.float32) - 128) / 128, rate


# --- music --------------------------------------------------------------------------------
Note = Tuple[float, float, int, int, float, float, float]   # start, length, instrument, note, loudness, pan, bend


def _mus(b: bytes):
    """Events of the game's own music format: (seconds, kind, channel, a, b)."""
    size, at = struct.unpack("<HH", b[4:8])
    end, t, out, vol = at + size, 0, [], [100] * 16
    while at < end:
        d = b[at]
        at += 1
        ch, kind = d & 15, (d >> 4) & 7
        ch = 9 if ch == 15 else ch + 1 if ch >= 9 else ch
        if kind == 0:
            out.append((t / 140, "off", ch, b[at] & 127, 0)); at += 1
        elif kind == 1:
            n = b[at]; at += 1
            if n & 128:
                vol[ch] = b[at] & 127; at += 1
            out.append((t / 140, "on", ch, n & 127, vol[ch]))
        elif kind == 2:
            out.append((t / 140, "bend", ch, (b[at] - 128) / 64.0, 0)); at += 1
        elif kind == 3:
            if b[at] in (10, 11):
                out.append((t / 140, "quiet", ch, 0, 0))
            at += 1
        elif kind == 4:
            c, v = b[at], b[at + 1]; at += 2
            if c == 0:
                out.append((t / 140, "program", ch, v, 0))
            elif c == 3:
                out.append((t / 140, "volume", ch, v, 0))
            elif c == 4:
                out.append((t / 140, "pan", ch, v, 0))
        elif kind == 6:
            break
        if d & 128:
            n = 0
            while True:
                q = b[at]; at += 1
                n = n * 128 + (q & 127)
                if not q & 128:
                    break
            t += n
    return out, t / 140


def _midi(b: bytes):
    _, tracks, div = struct.unpack(">HHH", b[8:14])
    at, ev = 14, []
    for k in range(tracks):
        size = struct.unpack(">I", b[at + 4:at + 8])[0]
        i, end, t, run = at + 8, at + 8 + size, 0, 0
        at = end

        def num(i):
            n = 0
            while True:
                q = b[i]; i += 1
                n = n * 128 + (q & 127)
                if not q & 128:
                    return n, i
        while i < end:
            d, i = num(i)
            t += d
            if b[i] & 128:
                run = b[i]; i += 1
            if run == 255:
                kind = b[i]
                n, i = num(i + 1)
                if kind == 0x51:
                    ev.append((t, 0, "tempo", 0, int.from_bytes(b[i:i + n], "big"), 0))
                i += n
            elif run in (0xF0, 0xF7):
                n, i = num(i)
                i += n
            else:
                c, kind = run & 15, run >> 4
                p = b[i]
                q = b[i + 1] if kind not in (12, 13) else 0
                i += 1 if kind in (12, 13) else 2
                if kind == 9 and q:
                    ev.append((t, 2, "on", c, p, q))
                elif kind in (8, 9):
                    ev.append((t, 1, "off", c, p, 0))
                elif kind == 12:
                    ev.append((t, 0, "program", c, p, 0))
                elif kind == 14:
                    ev.append((t, 0, "bend", c, ((q << 7 | p) - 8192) / 4096.0, 0))
                elif kind == 11 and p in (7, 10, 11, 120, 123):
                    ev.append((t, 0, {7: "volume", 10: "pan", 11: "expression"}.get(p, "quiet"), c, q, 0))
        ev.append((t, 3, "end", 0, 0, 0))
    ev.sort(key=lambda e: (e[0], e[1]))
    out, now, last, tempo = [], 0.0, 0, 500000
    for t, _, kind, c, p, q in ev:
        now += (t - last) * tempo / 1e6 / div
        last = t
        if kind == "tempo":
            tempo = p
        elif kind != "end":
            out.append((now, kind, c, p, q))
    return out, now


@lru_cache(maxsize=4)
def music(name: str) -> Tuple[List[Note], float]:
    """The notes of a tune, and how long it is before it starts over."""
    b, _ = lump(name)
    ev, length = _mus(b) if b[:4] == b"MUS\x1a" else _midi(b)
    prog, vol, exp, pan, bend = [0] * 16, [100] * 16, [127] * 16, [64] * 16, [0.0] * 16
    on: Dict[Tuple[int, int], list] = {}
    notes: List[Note] = []

    def stop(key, t):
        s = on.pop(key, None)
        if s:
            notes.append((s[0], max(0.02, t - s[0]), *s[1:]))
    for t, kind, c, p, q in ev:
        if kind == "on":
            stop((c, p), t)
            inst = 128 + p - 35 if c == 9 else prog[c]
            if 0 <= inst < 175:
                on[(c, p)] = [t, inst, p, q / 127 * vol[c] / 127 * exp[c] / 127, pan[c] / 127, bend[c]]
        elif kind == "off":
            stop((c, p), t)
        elif kind == "quiet":
            for k in [k for k in on if k[0] == c]:
                stop(k, t)
        else:
            {"program": prog, "volume": vol, "expression": exp, "pan": pan, "bend": bend}[kind][c] = p
    for k in list(on):
        stop(k, length)
    return sorted(notes), length
