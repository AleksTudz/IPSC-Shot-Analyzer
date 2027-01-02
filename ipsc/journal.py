"""The training log: what a shooter does well and loses on, over many stages and matches.

Kept on the user's own computer, as figures only, so stages and films can be moved or deleted. Every
stage is there once: saving it again after a correction replaces what was there.

Two rules hold throughout. A guess is never used as if it were known: habits that depend on which
shot hit what use only stages where the user has marked every shot. And nothing is called a habit
until there is enough of it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import mean, median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .i18n import tr as _tr
from . import applog, guns, review, scoring
from .models import MODE_SBS, Project, Shooter, Track
from . import aim, aimed
from .review import Bench, WhatIf

FILE_NAME = "training_log.json"
VERSION = 1


@dataclass
class Entry:
    """One shooter's run on one stage: enough to work out everything again, and nothing more."""
    id: str
    who: str                                # who it is, for the program
    name: str = ""                          # and for people
    date: str = ""                          # yyyy-mm-dd
    match: str = ""
    stage_no: str = ""
    stage: str = ""
    division: str = ""
    path: str = ""                          # the stage's file, when it has one
    shots: List[float] = field(default_factory=list)       # from the beep
    marks: List[str] = field(default_factory=list)         # what each was, "" = not said
    pauses: Dict[str, str] = field(default_factory=dict)   # shot number: "R", "J", "S" or "T"
    guns: Dict[str, List[str]] = field(default_factory=dict)      # shot number: the weapon used from there
    aim: Dict[str, List[float]] = field(default_factory=dict)     # shot number: leaving, moving, on target, how far
    seen: Dict[str, List[float]] = field(default_factory=dict)    # shot number: target size, aim on it, 1 = all the time
    starts: List[int] = field(default_factory=list)        # the first shot of each position
    needs: List[int] = field(default_factory=list)
    hits: Dict[str, int] = field(default_factory=dict)     # "S" is how many of "A" were on steel
    targets: List[str] = field(default_factory=list)       # the kind of target each shot was at, "" = not known
    major: bool = False
    score: float = 0.0
    time: float = 0.0
    best_hf: float = 0.0
    place: int = 0
    place_of: int = 0

    @property
    def title(self) -> str:
        no = self.stage_no.strip()
        name = self.stage.strip() or (_tr("Stage {0}", no) if no else _tr("Stage"))
        return f"{no}. {name}" if no and self.stage.strip() and no not in name else name

    def track(self) -> Track:
        """As a track again, so that everything is worked out by the same code as for an open stage."""
        h = self.hits
        s = Shooter(display_name=self.name, discipline=self.division, alpha=h.get("A", 0), charlie=h.get("C", 0),
                    delta=h.get("D", 0), mike=h.get("M", 0), no_shoot=h.get("N", 0), procedurals=h.get("P", 0),
                    steel=h.get("S", 0),
                    power_factor="Major" if self.major else "Minor", score=self.score, official_time=self.time,
                    stage_best_hf=self.best_hf)
        t = Track(shooter=s, beep_time=0.0)
        t.set_shots(list(self.shots))
        t.shot_marks = [[q, k] for q, k in zip(self.shots, self.marks) if k]
        t.target_kinds = [[q, k] for q, k in zip(self.shots, self.targets) if k]
        t.pauses = [[self.shots[int(i)], k] for i, k in self.pauses.items() if int(i) < len(self.shots)]
        t.guns = [[self.shots[int(i)], *g] for i, g in self.guns.items() if int(i) < len(self.shots) and len(g) == 2]
        for i, (size, held, whole) in ((int(i), v) for i, v in self.seen.items()):
            if 0 <= i < len(self.shots):
                s_, before = self.shots[i], self.shots[i - 1] if i else 0.0
                t.aimed.append({"t": s_, "g": [0, 0], "c": [[0, 0, size / 2, size / 2]], "pick": 0, "hand": 0, "was": -1,
                                "since": None if held < 0 else before if whole else s_ - held, "from": before})
        t.place_by_hand = True
        t.place_starts = [self.shots[i] for i in self.starts if 0 < i < len(self.shots)]
        t.place_needs = list(self.needs)
        return t


def who_is(sh: Shooter) -> str:
    name = f"{sh.first_name} {sh.last_name}".strip() or sh.display_name.strip()
    return " ".join(name.split()).casefold()


def own_id(track: Track) -> str:
    """The same run gets the same id, whichever file it comes from."""
    if track.log_id:
        return track.log_id
    said = f"{os.path.basename(track.video_path.replace(chr(92), '/'))}|{track.beep_time or 0:.1f}|{who_is(track.shooter)}"
    return hashlib.sha1(said.encode("utf-8")).hexdigest()[:16]


def _date(track: Track, path: str = "") -> str:
    for p in (track.video_path, path):
        try:
            return datetime.date.fromtimestamp(os.path.getmtime(p)).isoformat()
        except (OSError, ValueError, OverflowError):
            continue
    return datetime.date.today().isoformat()


def entry_of(project: Project, track: Track, path: str = "") -> Optional[Entry]:
    """None when there is too little to learn anything from: no name, or hardly any shots, or no beep."""
    rel = track.rel_shots()
    if track.beep_time is None or len(rel) < 3 or not who_is(track.shooter) or not scoring.is_hit_factor(project.sport):
        return None
    sh, now = track.shooter, review.places(track)
    if sh.dq:
        return None
    return Entry(
        id=own_id(track), who=who_is(sh), name=f"{sh.first_name} {sh.last_name}".strip() or sh.name(), date=_date(track, path),
        match=project.match_name, stage_no=str(project.stage_no or ""), stage=project.stage_name, division=sh.discipline,
        path=path, shots=[round(q, 3) for q in rel], marks=review.marks(track),
        pauses={str(i): k for i, k in review.pauses(track).items() if k in "RJST"},
        guns={str(i): list(g) for i, g in guns.starts(track).items()},
        aim={str(i): [round(v, 3) for v in (p.leave, p.move, p.hold, p.way)] for i, p in aim.of(track).items() if p.ok},
        seen={str(i): [round(q.size, 4), -1.0 if q.held is None else round(q.held, 3), int(q.whole)]
              for i, q in aimed.of(track).items() if q.size}, starts=[p.first for p in now],
        needs=[p.needed for p in now],
        hits={"A": sh.alpha, "C": sh.charlie, "D": sh.delta, "M": sh.mike, "N": sh.no_shoot, "P": sh.procedurals, "S": sh.steel},
        targets=review.targets(track),
        major=(sh.power_factor or "").lower() == "major", score=float(sh.score), time=float(track.result_time()),
        best_hf=float(sh.stage_best_hf or 0.0), place=int(sh.stage_place), place_of=int(sh.stage_place_of))


class Log:
    def __init__(self, path: Optional[Path] = None):
        if path is None:
            from .folders import data_dir
            path = data_dir() / FILE_NAME
        self.path = Path(path)
        self.entries: Dict[str, Entry] = {}
        self.same: Dict[str, str] = {}              # one person under two names: the other name -> the one used
        self.hidden: List[str] = []                 # taken out by hand, and not to come back by themselves
        self.broken = False
        self._read()

    def _read(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            applog.quiet("the training log couldn't be read", major=True)
            self.broken = True                      # never write over something that might be saved by hand
            return
        known = Entry.__dataclass_fields__
        for row in d.get("entries", []):
            try:
                e = Entry(**{k: v for k, v in row.items() if k in known})
                self.entries[e.id] = e
            except TypeError:
                continue
        self.same = dict(d.get("same", {}))
        self.hidden = list(d.get("hidden", []))

    def save(self):
        if self.broken:
            try:
                os.replace(self.path, self.path.with_suffix(".damaged.json"))
            except OSError:
                applog.quiet("the damaged training log couldn't be set aside", major=True)
                return
            self.broken = False
        text = json.dumps({"version": VERSION, "same": self.same, "hidden": self.hidden,
                           "entries": [asdict(e) for e in self.entries.values()]}, ensure_ascii=False, indent=0)
        tmp = self.path.with_suffix(".tmp")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)

    # ------------------------------------------------------------------ putting in and taking out
    def add(self, e: Optional[Entry], by_hand=False) -> bool:
        """True if this changed anything."""
        if e is None or (e.id in self.hidden and not by_hand):
            return False
        if e.id in self.hidden:
            self.hidden.remove(e.id)
        old = self.entries.get(e.id)
        if old is not None:
            e.date = old.date                       # it may have been put right by hand
            e.path = e.path or old.path
            if not e.best_hf:
                e.best_hf, e.place, e.place_of = old.best_hf, old.place, old.place_of
        if old == e:
            return False
        self.entries[e.id] = e
        return True

    def add_project(self, project: Project, path: str = "", by_hand=False) -> int:
        n = 0
        for t in project.tracks[:2 if project.mode == MODE_SBS else 1]:
            e = entry_of(project, t, path)
            if e is not None:
                t.log_id = e.id                     # it keeps its place in the log even if the beep is moved
                n += self.add(e, by_hand)
        return n

    def read_folder(self, folder: str, progress=None, cancel=None) -> Tuple[int, int]:
        """Every saved stage in a folder and what is below it. (added or changed, looked at)"""
        files = [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if f.endswith(".ipsc.json")]
        changed = 0
        for i, f in enumerate(sorted(files)):
            if cancel and cancel():
                break
            if progress:
                progress(i / max(1, len(files)), os.path.basename(f))
            try:
                with open(f, encoding="utf-8") as fh:
                    changed += self.add_project(Project.from_json(fh.read()), f, by_hand=True)
            except Exception:  # noqa: BLE001 - one bad file must not stop the rest
                applog.quiet("a stage couldn't be read for the training log")
                continue
        return changed, len(files)

    def remove(self, ids: Iterable[str]):
        for i in list(ids):
            if self.entries.pop(i, None) is not None and i not in self.hidden:
                self.hidden.append(i)

    def person(self, who: str) -> str:
        seen = set()
        while who in self.same and who not in seen:
            seen.add(who)
            who = self.same[who]
        return who

    def join(self, other: str, into: str):
        if self.person(other) != self.person(into):
            self.same[self.person(other)] = self.person(into)

    def people(self) -> List[Tuple[str, str, int]]:
        """(who, name, how many stages), most stages first."""
        rows: Dict[str, List[Entry]] = {}
        for e in self.entries.values():
            rows.setdefault(self.person(e.who), []).append(e)
        out = [(w, next((e.name for e in es if e.who == w), es[0].name), len(es)) for w, es in rows.items()]
        return sorted(out, key=lambda r: (-r[2], r[1]))

    def of(self, who: str, match: str = "", division: str = "", since: str = "") -> List[Entry]:
        """A shooter's stages, oldest first."""
        out = [e for e in self.entries.values() if self.person(e.who) == who and (not match or e.match == match)
               and (not division or e.division == division) and (not since or e.date >= since)]
        return sorted(out, key=lambda e: (e.date, e.match, _number(e.stage_no), e.title))


def _number(s: str):
    digits = "".join(c for c in s if c.isdigit())
    return int(digits) if digits else 0


# ------------------------------------------------------------------ figures for one stage
@dataclass
class Figure:
    name: str
    unit: str
    digits: int
    less_is_better: bool
    alike: bool                             # can be compared between stages as it is


FIGURES = {
    "hf_pct": Figure(_tr("Share of the stage winner's hit factor"), " %", 1, False, True),
    "alpha_pct": Figure(_tr("Alphas, steel not counted"), " %", 0, False, True),
    "extra": Figure(_tr("Extra shots"), "", 0, True, True),
    "penalties": Figure(_tr("Misses, no-shoots and procedurals"), "", 0, True, True),
    "first": Figure(_tr("First shot"), " s", 2, True, False),
    "split": Figure(_tr("Average split"), " s", 2, True, False),
    "transition": Figure(_tr("Average transition"), " s", 2, True, False),
    "aim_leave": Figure(_tr("Transitions: leaving the target"), " s", 2, True, True),
    "aim_move": Figure(_tr("Transitions: moving the gun"), " s", 2, True, False),
    "aim_hold": Figure(_tr("Transitions: gun still before the shot"), " s", 2, True, False),
    "on": Figure(_tr("Aim on a new target before the shot"), " s", 2, True, False),
    "on_large": Figure(_tr("Aim on a new target, large targets"), " s", 2, True, True),
    "on_small": Figure(_tr("Aim on a new target, small targets"), " s", 2, True, True),
    "on_steel": Figure(_tr("Aim on a new target, steel"), " s", 2, True, True),
    "move": Figure(_tr("Average time between positions"), " s", 2, True, False),
    "reload": Figure(_tr("Average reload"), " s", 2, True, True),
    "gun": Figure(_tr("Average weapon change"), " s", 2, True, True),
    "hf": Figure(_tr("Hit factor"), "", 2, False, False),
}


def figures(e: Entry) -> Dict[str, Optional[float]]:
    t = e.track()
    now = review.places(t)
    g, kinds = review.gaps(t), review.sorts(t, now)
    by = lambda k: [x for x, q in zip(g, kinds) if q == k]                 # noqa: E731
    avg = lambda v: mean(v) if v else None                                # noqa: E731
    hits = sum(e.hits.get(k, 0) for k in "ACDM")
    on_steel = min(e.hits.get("S", 0), e.hits.get("A", 0))
    marked = all(e.marks) if e.marks else False
    needed = sum(e.needs) if e.needs and all(e.needs) else 0
    extra = e.marks.count("X") if marked else len(e.shots) - needed if needed else \
        len(e.shots) - hits if hits and len(e.shots) >= hits else None
    seen = aimed.of(t)
    on = aimed.first_ones(t, seen)
    return {
        "on": avg(list(on.values())), "on_large": avg([v for i, v in on.items() if not seen[i].small]),
        "on_steel": avg([v for i, v in on.items() if seen[i].kind in review.STEEL]),
        "on_small": avg([v for i, v in on.items() if seen[i].small]),
        "hf": e.score / e.time if e.time > 0 and hits else None,
        "hf_pct": min(100.0, 100 * e.score / e.time / e.best_hf) if e.time > 0 and e.best_hf > 0 and hits + e.score else None,
        # on steel there is nothing but alphas, so it says nothing of how well they were placed
        "alpha_pct": 100 * max(0, e.hits.get("A", 0) - on_steel) / (hits - on_steel) if hits > on_steel else None,
        "extra": float(max(0, extra)) if extra is not None else None,
        "penalties": float(sum(e.hits.get(k, 0) for k in "MNP")) if hits else None,
        "first": g[0] if g else None, "split": avg(by("split")), "transition": avg(by("transition")),
        "move": avg(by("move")), "reload": avg([r["time"] for r in review.reloads(t, now)]),
        "gun": avg([r["time"] for r in review.gun_changes(t, now)]),
        **{f"aim_{k}": avg([v[n] for v in e.aim.values()]) for n, k in enumerate(("leave", "move", "hold"))},
    }


# ------------------------------------------------------------------ over time
def trend(values: Sequence[Optional[float]], key: str) -> Optional[dict]:
    """The later half against the earlier one, with a word on whether it is more than chance."""
    v = [x for x in values if x is not None]
    if len(v) < 6:
        return None
    a, b = v[:len(v) // 2], v[len(v) // 2:]
    d = mean(b) - mean(a)
    spread = math.sqrt((_var(a) / len(a)) + (_var(b) / len(b)))
    sure = abs(d) > 2 * spread if spread > 0 else abs(d) > 1e-9
    better = (d < 0) == FIGURES[key].less_is_better
    return {"before": mean(a), "after": mean(b), "change": d, "sure": sure, "better": better, "n": len(v)}


def _var(v):
    m = mean(v)
    return sum((x - m) ** 2 for x in v) / max(1, len(v) - 1)


TRAIN = {"alpha": _tr("More alphas"), "penalties": _tr("Fewer misses and penalties"), "extra": _tr("Fewer extra shots"),
         "split": _tr("10 % faster splits"), "transition": _tr("10 % faster transitions"),
         "aim_leave": _tr("0.05 s sooner off each target"), "aim_hold": _tr("0.05 s less with the gun still before firing"),
         "on": _tr("0.05 s sooner once the aim is on a new target"),
         "move": _tr("0.3 s faster each time you change position"), "reload": _tr("0.3 s faster reloads, standing still"),
         "gun": _tr("0.3 s faster weapon changes, standing still"),
         "first": _tr("0.2 s faster first shot"), "jam": _tr("No malfunctions")}


def to_train(entries: Sequence[Entry]) -> List[dict]:
    """What would have given the most, over all these stages: the share of the hit factor gained, on average."""
    gains: Dict[str, List[float]] = {k: [] for k in TRAIN}
    used = 0
    for e in entries:
        t = e.track()
        b = Bench(t)
        p0, t0, h0 = b.real()
        if h0 <= 0 or not any(b.kinds):
            continue
        used += 1
        better = ["A" if k in "CD" else k for k in b.kinds]
        clean = ["A" if k == "M" else k for k in b.kinds]
        f = figures(e)
        rows = {
            "alpha": b.run(WhatIf(kinds=better))[2],
            "penalties": b.run(WhatIf(kinds=clean, no_shoot=-t.shooter.no_shoot, procedurals=-t.shooter.procedurals))[2],
            "split": b.run(WhatIf(split_pct=10))[2], "transition": b.run(WhatIf(transition_pct=10))[2],
            "move": b.run(WhatIf(move_s=0.3))[2], "reload": b.run(WhatIf(reload_s=0.3))[2], "gun": b.run(WhatIf(gun_s=0.3))[2],
            "first": b.run(WhatIf(first_s=0.2))[2], "jam": b.run(WhatIf(no_jam=True))[2]}
        if all(e.marks):
            rows["extra"] = b.run(WhatIf(never=[i for i, k in enumerate(b.kinds) if k == "X"]))[2]
        else:                                   # how many is known, which ones is not: the usual pause for each
            n = f["extra"] or 0
            rows["extra"] = p0 / max(0.1, t0 - min(n * b.usual, 0.5 * t0))
        for n, k in ((0, "aim_leave"), (2, "aim_hold")):         # only where it has been measured
            if e.aim and not (k == "aim_hold" and b.held):       # the same time seen in another way: not both
                rows[k] = p0 / max(0.1, t0 - sum(min(0.05, v[n]) for v in e.aim.values()))
        if b.held:
            rows["on"] = b.run(WhatIf(aim_s=0.05))[2]
        for k, h in rows.items():
            gains[k].append(100 * (h / h0 - 1))
    out = []
    for k, v in gains.items():
        if v and mean(v) > 0.05:
            out.append({"key": k, "name": TRAIN[k], "gain": mean(v), "on": sum(x > 0.05 for x in v), "of": len(v)})
    return sorted(out, key=lambda r: -r["gain"])


# ------------------------------------------------------------------ habits
MIN_SHOTS, MIN_GROUP, MIN_STAGES = 60, 12, 3


def _chance(a: int, n: int, b: int, m: int) -> float:
    """How likely a difference this large is by chance alone (Fisher's exact test, both ways)."""
    k, total = a + b, n + m
    top = min(k, n)
    low = max(0, k - m)
    # by logarithms: the numbers get far too big otherwise
    lg = math.lgamma

    def p(x):
        return math.exp(lg(n + 1) - lg(x + 1) - lg(n - x + 1) + lg(m + 1) - lg(k - x + 1) - lg(m - k + x + 1)
                        - lg(total + 1) + lg(k + 1) + lg(total - k + 1))
    seen = p(a)
    return min(1.0, sum(q for q in (p(x) for x in range(low, top + 1)) if q <= seen * (1 + 1e-7)))


def _rows(entries):
    """Every shot in the stages where each has been marked, with what came before it."""
    for e in entries:
        if not e.marks or not all(e.marks):
            continue
        t = e.track()
        now = review.places(t)
        kinds, g = review.sorts(t, now), review.gaps(t)
        n = len(kinds)
        seen = aimed.of(t)
        on = aimed.first_ones(t, seen)
        holds = {int(i): v[2] for i, v in e.aim.items()}
        for i, (k, m) in enumerate(zip(kinds, e.marks)):
            yield {"stage": e.id, "mark": m, "before": k, "gap": g[i], "late": i >= 2 * n / 3, "early": i < n / 3,
                   "after_reload": e.pauses.get(str(i)) == "R",
                   "hold": holds.get(i), "on": on.get(i), "small": seen[i].small if i in seen else None, "second": i > 0 and e.marks[i - 1] not in "ACD", "place": sum(p.first <= i for p in now)}


HABITS = (
    # key, what is counted, among whom, the group, against, how it reads
    ("move", "poor", lambda r: r["before"] == "move", lambda r: r["before"] in ("split", "transition"),
     _tr("the first shot in a new position"), _tr("the other shots")),
    ("transition", "poor", lambda r: r["before"] == "transition", lambda r: r["before"] == "split",
     _tr("the first shot on a new target"), _tr("the shot after it")),
    ("hold", "poor", lambda r: r["short"] is True, lambda r: r["short"] is False,
     _tr("the first shot on a target when the gun was still only briefly"), _tr("those where it was still longer")),
    ("on", "poor", lambda r: r["quick"] is True, lambda r: r["quick"] is False,
     _tr("the first shot on a target after a short time with the aim on it"), _tr("those after a longer time")),
    ("small", "poor", lambda r: r["small"] is True, lambda r: r["small"] is False, _tr("shots at small targets"), _tr("those at large ones")),
    ("late", "poor", lambda r: r["late"], lambda r: not r["late"], _tr("the last third of the run"), _tr("the rest of it")),
    ("first", "poor", lambda r: r["before"] == "first", lambda r: r["before"] != "first", _tr("the very first shot"), _tr("the others")),
    ("reload", "poor", lambda r: r["after_reload"], lambda r: not r["after_reload"], _tr("the first shot after a reload"), _tr("the others")),
    ("extra_late", "extra", lambda r: r["late"], lambda r: not r["late"], _tr("the last third of the run"), _tr("the rest of it")),
    ("extra_move", "extra", lambda r: r["before"] == "move" or r["place"] > 1, lambda r: r["place"] == 1,
     _tr("later positions"), _tr("the first position")),
)


def habits(entries: Sequence[Entry]) -> dict:
    """What the marked stages say about where the poor hits and the extra shots come."""
    rows = list(_rows(entries))
    for key, name in (("hold", "short"), ("on", "quick")):           # short and long are by the shooter's own usual
        known = sorted(r[key] for r in rows if r[key] is not None)
        for r in rows:
            r[name] = None if r[key] is None else r[key] < known[len(known) // 2]
    stages = len({r["stage"] for r in rows})
    out = {"stages": stages, "shots": len(rows), "enough": stages >= MIN_STAGES and len(rows) >= MIN_SHOTS, "found": [],
           "even": []}
    if not out["enough"]:
        return out
    for key, what, one, other, name, against in HABITS:
        hit = (lambda r: r["mark"] in "CDMN") if what == "poor" else (lambda r: r["mark"] == "X")
        pool = [r for r in rows if r["mark"] != "X"] if what == "poor" else rows
        a, b = [r for r in pool if one(r)], [r for r in pool if other(r)]
        if min(len(a), len(b)) < MIN_GROUP or len({r["stage"] for r in a}) < MIN_STAGES:
            continue
        x, y = sum(map(hit, a)), sum(map(hit, b))
        if not x and not y:
            continue                                # it never happens: nothing to say
        pa, pb = 100 * x / len(a), 100 * y / len(b)
        c = _chance(x, len(a), y, len(b))
        row = {"key": key, "what": what, "name": name, "against": against, "share": pa, "other": pb, "n": len(a), "m": len(b),
               "chance": c}
        # Several things are looked at together, so one of them stands out now and then for no reason:
        # it takes more than usual to be called a habit.
        (out["found"] if c < 0.02 and abs(pa - pb) >= 5 else out["even"]).append(row)
    out["found"].sort(key=lambda r: r["chance"])
    return out


def say(h: dict) -> str:
    name = h["name"][0].upper() + h["name"][1:]
    what = _tr("not an alpha") if h["what"] == "poor" else _tr("an extra shot")
    text = (_tr("{0}: {1:.0f} % of the time {2}, against {3:.0f} % for {4}. Clearly more often ({5} and {6} shots).")
            if h["share"] > h["other"] else
            _tr("{0}: {1:.0f} % of the time {2}, against {3:.0f} % for {4}. Clearly less often ({5} and {6} shots)."))
    return text.format(name, h["share"], what, h["other"], h["against"], h["n"], h["m"])
