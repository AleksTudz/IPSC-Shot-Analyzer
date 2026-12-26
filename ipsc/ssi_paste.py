"""Read a stage's scores from text the user copied out of their own browser.

Shoot'n Score It's per-stage page shows every competitor's hits - Name, HF, TIME, PTS, A, C, D, M,
PROC, NS - but that page is disallowed to automated clients by the site's robots.txt (see the note in
ssi_public.py), so the app does not fetch it. This module is the other way round: the user opens the
page themselves, selects the table, copies it, and pastes it in here. Nothing is fetched; this is
plain text parsing.

Two shapes of paste are handled, because what lands on the clipboard depends on the browser and the
page's layout at the time:

  labelled   Name 1. Eastcastle HF 6.2702 TIME 15.47 PTS 97 A 17 C 4 D 0 M 0 PROC 0 NS 0 VRF Y
  tabular    1. Eastcastle <tab> 6.2702 <tab> 15.47 <tab> 97 <tab> 17 <tab> 4 <tab> 0 ...

Both may carry many rows at once, and may be wrapped across lines. The stage header, if it is in the
paste too, gives the round count ("Rounds: 21"), which is the stage minimum.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from .i18n import tr as _tr

# label, then its value - the order the page lays them out in
LABELS = ("HF", "TIME", "PTS", "A", "C", "D", "M", "PROC", "NS")

_NUM = r"[-+]?\d+(?:[.,]\d+)?"

_LABELLED = re.compile(
    r"(?:Name\s+)?(\d+)\s*\.\s*(.+?)\s+"
    r"HF\s+(" + _NUM + r")\s+"
    r"TIME\s+(" + _NUM + r")\s+"
    r"PTS\s+(" + _NUM + r")\s+"
    r"A\s+(\d+)\s+"
    r"C\s+(\d+)\s+"
    r"D\s+(\d+)\s+"
    r"M\s+(\d+)\s+"
    r"PROC\s+(\d+)\s+"
    r"NS\s+(\d+)"
    r"(?:\s+VRF\s+([YNyn]))?",
    re.S | re.I)

_ROUNDS = re.compile(r"\bRounds\s*:?\s*(\d{1,3})\b", re.I)
_MAXPTS = re.compile(r"\bMax\s+points\s*:?\s*(\d{1,4})\b", re.I)


@dataclass
class PastedRow:
    rank: Optional[int] = None
    name: str = ""
    hit_factor: Optional[float] = None
    time: Optional[float] = None
    points: Optional[int] = None
    a: int = 0
    c: int = 0
    d: int = 0
    miss: int = 0
    procedural: int = 0
    no_shoot: int = 0
    verified: Optional[bool] = None

    @property
    def hits(self) -> int:
        return self.a + self.c + self.d

    @property
    def scored(self) -> int:
        """Rounds that reached a target or were missed - what the stage asked for, usually."""
        return self.a + self.c + self.d + self.miss

    def label(self) -> str:
        bits = [f"{self.rank}." if self.rank else "", self.name]
        tail = f"{self.a}A {self.c}C {self.d}D"
        if self.miss:
            tail += f" {self.miss}M"
        if self.no_shoot:
            tail += f" {self.no_shoot}NS"
        if self.procedural:
            tail += f" {self.procedural}P"
        if self.time is not None:
            tail += f" · {self.time:.2f} s"
        if self.hit_factor is not None:
            tail += _tr(" · HF {0:.4f}", self.hit_factor)
        return " ".join(b for b in bits if b) + "  —  " + tail


def _f(v: str) -> Optional[float]:
    try:
        return float(v.replace(",", "."))
    except (TypeError, ValueError):
        return None


def _i(v: str) -> int:
    try:
        return int(float(v.replace(",", ".")))
    except (TypeError, ValueError):
        return 0


def _clean_name(raw: str) -> str:
    """Tidy a name cell: drop a stray leading 'Name', collapse the whitespace a wrap introduced."""
    n = re.sub(r"\s+", " ", raw).strip(" \t\r\n|")
    n = re.sub(r"^Name\b[\s:]*", "", n, flags=re.I).strip()
    return n


def _from_labelled(text: str) -> List[PastedRow]:
    out = []
    for m in _LABELLED.finditer(text):
        name = _clean_name(m.group(2))
        if not name:
            continue
        v = m.group(12)
        out.append(PastedRow(rank=_i(m.group(1)), name=name,
                             hit_factor=_f(m.group(3)), time=_f(m.group(4)), points=_i(m.group(5)),
                             a=_i(m.group(6)), c=_i(m.group(7)), d=_i(m.group(8)), miss=_i(m.group(9)),
                             procedural=_i(m.group(10)), no_shoot=_i(m.group(11)),
                             verified=None if not v else v.upper() == "Y"))
    return out


def _split_cells(line: str) -> List[str]:
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    if "|" in line:
        return [c.strip() for c in line.split("|")]
    return [c for c in re.split(r"\s{2,}", line.strip()) if c]


def _from_tabular(text: str) -> List[PastedRow]:
    """A row of cells: name (maybe with its rank) then HF, TIME, PTS, A, C, D, M, PROC, NS."""
    out = []
    for line in text.splitlines():
        cells = _split_cells(line)
        if len(cells) < 10:
            continue
        # find the first cell that starts the run of numbers; everything before it is the name
        start = None
        for i in range(1, len(cells)):
            run = cells[i:i + 9]
            if len(run) == 9 and all(re.fullmatch(_NUM, c or "") for c in run):
                start = i
                break
        if start is None:
            continue
        head = " ".join(cells[:start])
        rank = None
        mr = re.match(r"\s*(\d+)\s*\.\s*(.*)", head)
        if mr:
            rank, head = _i(mr.group(1)), mr.group(2)
        name = _clean_name(head)
        if not name or re.fullmatch(_NUM, name):
            continue
        hf, tm, pts, a, c, d, miss, proc, ns = cells[start:start + 9]
        vrf = cells[start + 9].strip() if len(cells) > start + 9 else ""
        out.append(PastedRow(rank=rank, name=name, hit_factor=_f(hf), time=_f(tm), points=_i(pts),
                             a=_i(a), c=_i(c), d=_i(d), miss=_i(miss), procedural=_i(proc), no_shoot=_i(ns),
                             verified=(vrf.upper() == "Y") if vrf.upper() in ("Y", "N") else None))
    return out


def parse_scores(text: str) -> List[PastedRow]:
    """Every score row in the pasted text. Labelled form first; it is the stricter match."""
    if not text or not text.strip():
        return []
    rows = _from_labelled(text)
    if rows:
        return rows
    return _from_tabular(text)


def parse_rounds(text: str) -> Optional[int]:
    """The stage's round count, if the header came along with the paste.

    'Rounds: 21' is the minimum the stage calls for, which is exactly what the result screen wants.
    'Max points' is a cross-check: IPSC paper scores 5 a hit, so max points / 5 should agree.
    """
    m = _ROUNDS.search(text)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 200 else None
    mp = _MAXPTS.search(text)
    if mp and int(mp.group(1)) % 5 == 0:
        n = int(mp.group(1)) // 5
        return n if 1 <= n <= 200 else None
    return None


def pick(rows: List[PastedRow], first: str = "", last: str = "") -> Optional[PastedRow]:
    """The row that looks like this shooter, by name. None when nothing matches well enough."""
    want = {w for w in re.split(r"\s+", f"{first} {last}".strip().lower()) if w}
    if not want or not rows:
        return None
    best, score = None, 0
    for r in rows:
        have = {w for w in re.split(r"\s+", r.name.lower()) if w}
        hit = len(want & have)
        if hit > score:
            best, score = r, hit
    return best if score else None
