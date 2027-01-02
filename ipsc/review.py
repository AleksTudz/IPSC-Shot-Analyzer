"""Going through a run afterwards: what each shot was, what happened in each position, and what if.

Nothing here draws or changes the real result. Times are seconds from the beep, as filmed; points
always start from the ones that were entered, so the real run comes out exactly as it was scored.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple

from .i18n import N_, tr as _tr
from . import guns, scoring

KINDS = {"A": N_("Alpha"), "C": N_("Charlie"), "D": N_("Delta"), "M": N_("Miss"), "N": N_("No-shoot"), "X": N_("Extra")}
SAME = 0.08                 # a shot moved less than this is still the same shot
SPLIT_LO, SPLIT_HI = 0.25, 0.40


def value(shooter, kind: str) -> float:
    a, c, d = scoring.hit_values(shooter)
    return {"A": a, "C": c, "D": d, "M": -10.0, "N": -10.0}.get(kind, 0.0)


# ------------------------------------------------------------------ what each shot was
def marks(track) -> List[str]:
    """What the user said each shot was, "" where nothing has been said."""
    shots = track.sorted_shots()
    out, best = [""] * len(shots), [SAME] * len(shots)
    for t, kind in track.shot_marks:
        if not shots:
            break
        i = min(range(len(shots)), key=lambda k: abs(shots[k] - t))
        if abs(shots[i] - t) < best[i] and kind in KINDS:
            out[i], best[i] = kind, abs(shots[i] - t)
    return out


def mark(track, i: int, kind: str) -> None:
    now, shots = marks(track), track.sorted_shots()
    now[i] = kind if kind in KINDS else ""
    track.shot_marks = [[t, k] for t, k in zip(shots, now) if k]


def count(kinds: Sequence[str]) -> Dict[str, int]:
    return {k: sum(q == k for q in kinds) for k in KINDS}


def entered(shooter) -> Dict[str, int]:
    return {"A": shooter.alpha, "C": shooter.charlie, "D": shooter.delta, "M": shooter.mike, "N": shooter.no_shoot}


def differences(track) -> Dict[str, int]:
    """Marked minus entered, for the kinds that do not agree.

    Every A, C and D needs a shot. A miss does not have to: the target may never have been shot
    at. So fewer misses marked than entered is fine, and the same goes for no-shoots, which are
    often the same shot as a hit.
    """
    got, want = count(marks(track)), entered(track.shooter)
    out = {k: got[k] - want[k] for k in want if got[k] != want[k]}
    return {k: v for k, v in out.items() if v > 0 or k not in "MN"}


def use_as_result(track) -> None:
    """Make the marked shots the stage's hits. Misses and no-shoots without a shot stay as they were."""
    sh, got = track.shooter, count(marks(track))
    sh.alpha, sh.charlie, sh.delta = got["A"], got["C"], got["D"]
    sh.steel = steel_hits(track)
    sh.mike, sh.no_shoot = max(sh.mike, got["M"]), max(sh.no_shoot, got["N"])
    sh.score = max(0.0, scoring.ipsc_points(sh))


def filled(track) -> List[str]:
    """A kind for every shot: the marked ones as marked, the rest of the entered hits spread evenly."""
    out = marks(track)
    got, want = count(out), entered(track.shooter)
    open_ = [i for i, k in enumerate(out) if not k]
    if not open_ or not sum(want[k] for k in "ACDM"):
        return out
    left = {k: max(0, want[k] - got[k]) for k in "ACDM"}
    while sum(left.values()) > len(open_):              # more hits than shots left: the plain ones give way
        k = max(left, key=lambda q: left[q])
        left[k] -= 1
    rest = {k: left[k] for k in "CDM"}
    rest["X"] = len(open_) - sum(left.values())
    odd = [k for _, _, k in sorted(((j + 0.5) / n, i, k) for i, (k, n) in enumerate(rest.items()) for j in range(n))]
    # there is no charlie or delta on steel, so those go to the others as far as they will
    on = targets(track)
    paper = [i for i in open_ if on[i] not in STEEL]
    if len(odd) <= len(paper) < len(open_):
        for i in open_:
            out[i] = "A"
        open_ = paper
    row = ["A"] * len(open_)
    for i, k in enumerate(odd):
        row[int((i + 0.7) * len(row) / len(odd))] = k
    for i, k in zip(open_, row):
        out[i] = k
    return out


# ------------------------------------------------------------------ what kind of target each shot was at
TARGETS = {"paper": N_("Paper target"), "popper": N_("Popper"), "plate": N_("Steel plate")}
STEEL = ("popper", "plate", "steel")      # "steel": said to be steel, and not which


def targets_said(track) -> List[str]:
    """The kind of target for each shot where the user has said so, "" elsewhere."""
    shots = track.sorted_shots()
    out, best = [""] * len(shots), [SAME] * len(shots)
    for t, kind in track.target_kinds:
        if not shots:
            break
        i = min(range(len(shots)), key=lambda k: abs(shots[k] - t))
        if abs(shots[i] - t) < best[i] and (kind in TARGETS or kind in STEEL):
            out[i], best[i] = kind, abs(shots[i] - t)
    return out


def targets(track) -> List[str]:
    """The kind of target for each shot: as the user has said, else as seen in the film, else ""."""
    out, shots = targets_said(track), track.sorted_shots()
    for r in track.aimed:
        if r.get("pick", -1) >= 0 and r.get("kind") in TARGETS:
            i = next((k for k, s in enumerate(shots) if abs(s - r["t"]) < SAME), None)
            if i is not None:
                out[i] = r["kind"] if not out[i] or out[i] == "steel" and r["kind"] in STEEL else out[i]
    return out


def set_target(track, i: int, kind: str) -> None:
    now, shots = targets_said(track), track.sorted_shots()
    now[i] = kind if kind in TARGETS or kind in STEEL else ""
    track.target_kinds = [[t, k] for t, k in zip(shots, now) if k]
    if kind in STEEL and marks(track)[i] in ("C", "D"):
        mark(track, i, "A")                             # steel is hit or it isn't


def hit_steel(track, i: int) -> None:
    """A hit on steel: an alpha, and the target was steel. Which kind, if that is known, stays."""
    mark(track, i, "A")
    if targets(track)[i] not in STEEL:
        set_target(track, i, "steel")


def seen_as(track, kinds: Sequence[str]) -> List[str]:
    """The same marks, with "S" for the alphas that were on steel. To show, not to count with."""
    return ["S" if k == "A" and q in STEEL else k for k, q in zip(kinds, targets(track))]


def steel_hits(track) -> int:
    """How many of the shots marked as alphas were on steel."""
    return sum(m == "A" and k in STEEL for m, k in zip(marks(track), targets(track)))


# ------------------------------------------------------------------ what the time before a shot was
PAUSES = {"S": N_("Split"), "T": N_("Transition"), "R": N_("Reload"), "J": N_("Malfunction"), "-": N_("No reload")}
QUICKEST = 0.75             # nobody has a new magazine in and a shot away faster than this


def pauses(track) -> Dict[int, str]:
    """What the user has said about the time before a shot: {shot: one of PAUSES}."""
    shots, out, best = track.sorted_shots(), {}, {}
    for t, kind in track.pauses:
        if not shots:
            break
        i = min(range(len(shots)), key=lambda k: abs(shots[k] - t))
        d = abs(shots[i] - t)
        if i and kind in PAUSES and d < best.get(i, SAME):
            out[i], best[i] = kind, d
    return out


def before(track) -> Dict[int, str]:
    """pauses(), with "G" where another weapon was taken up. That is what the time went to, whatever else was said,
    unless something went wrong."""
    out = pauses(track)
    out.update({i: "G" for i in guns.changes(track) if out.get(i) != "J"})
    return out


def set_pause(track, i: int, kind: str) -> None:
    """A split or a transition is within a position, so no position can start at that shot."""
    if kind in ("S", "T") and (track.place_by_hand or any(track.place_needs)):
        join_at(track, i)
    set_pause_only(track, i, kind)


def set_pause_only(track, i: int, kind: str) -> None:
    now, shots = pauses(track), track.sorted_shots()
    now.pop(i, None)
    if kind in PAUSES and 0 < i < len(shots):
        now[i] = kind
    track.pauses = [[shots[k], v] for k, v in sorted(now.items())]


def maybe_reloads(track) -> List[int]:
    """Shots with a pause before them that could hold a reload, where the user hasn't said.

    With the rounds in the gun known there has to be one before it runs dry, so the longest pause
    up to there is the one. Otherwise every pause that stands out is worth a look.
    """
    said, g = before(track), gaps(track)
    n = len(g)
    if n < 3:
        return []
    known = [i for i, k in said.items() if k in ("R", "G")]          # another weapon is loaded too
    size, out = int(track.rounds_in_gun or 0), []
    if size > 0:
        at = 0                                      # the first shot from this magazine
        while n - at > size:
            done = [i for i in known if at < i <= at + size]
            if done:
                at = done[-1]
                continue
            may = [i for i in range(at + 1, at + size + 1) if i < n and i not in said and g[i] >= QUICKEST]
            if not may:
                break                               # more shots than the gun holds: the number must be wrong
            at = max(may, key=lambda i: g[i])
            out.append(at)
        return out
    usual = median(g[1:])
    return [i for i in range(1, n) if i not in said and g[i] >= max(QUICKEST, 2.2 * usual)]


def reloads(track, now: Optional[Sequence["Place"]] = None) -> List[dict]:
    """The reloads there were: before which shot, how long from shot to shot, and if it was on the way."""
    g, starts = gaps(track), {p.first for p in (places(track) if now is None else now)}
    return [{"shot": i, "time": g[i], "moving": i in starts} for i, k in sorted(before(track).items()) if k == "R"]


def gun_changes(track, now: Optional[Sequence["Place"]] = None) -> List[dict]:
    """The changes of weapon: before which shot, how long from shot to shot, if it was on the way, and to what."""
    g, first, to = gaps(track), {p.first for p in (places(track) if now is None else now)}, guns.changes(track)
    return [{"shot": i, "time": g[i], "moving": i in first, "gun": q} for i, q in sorted(to.items())]


# ------------------------------------------------------------------ positions
@dataclass
class Place:
    first: int                      # shots first..last-1
    last: int
    needed: int = 0                 # 0 = not said
    arrive: Optional[float] = None  # seconds from the beep, when it was filmed from above
    leave: Optional[float] = None

    @property
    def shots(self) -> int:
        return self.last - self.first


def _starts_by_gap(rel: Sequence[float]) -> List[int]:
    """The first shot of each position, from the long pauses. A run has no shots while running."""
    gaps = [b - a for a, b in zip(rel, rel[1:])]
    if not gaps:
        return [0]
    long_ = max(1.1, 2.6 * median(gaps))
    return [0] + [i + 1 for i, g in enumerate(gaps) if g > long_]


def places(track, stops: Optional[Sequence[tuple]] = None) -> List[Place]:
    """The positions of a run, in order, with the shots fired in each.

    As the user divided it, if they have; else by where the shooter stood, when that is known;
    else by the long pauses between shots.
    """
    shots, beep = track.sorted_shots(), track.beep_time
    if not shots or beep is None:
        return []
    rel = [t - beep for t in shots]
    stops = track.trace_stops if stops is None else stops
    spans = [None]
    if track.place_by_hand:
        starts = sorted({0} | {min(range(len(shots)), key=lambda k: abs(shots[k] - t)) for t in track.place_starts})
    elif len(stops) > 1:
        # a shot on the way counts to the stop it is nearest in time
        at = [min(range(len(stops)), key=lambda k: max(stops[k][0] - t, t - stops[k][1], 0.0)) for t in shots]
        starts = [0] + [i for i in range(1, len(at)) if at[i] != at[i - 1]]
        spans = [(stops[at[i]][0] - beep, stops[at[i]][1] - beep) for i in starts]
    else:
        starts = _starts_by_gap(rel)
    if not track.place_by_hand:                     # the user knows better than the pauses and the film
        said = pauses(track)
        keep = [k for k, i in enumerate(starts) if said.get(i) not in ("S", "T")]
        if len(spans) == len(starts) and spans[0]:
            ends = [q - 1 for q in keep[1:]] + [len(starts) - 1]
            spans = [(spans[k][0], spans[e][1]) for k, e in zip(keep, ends)]
        starts = [starts[k] for k in keep]
    out = []
    for k, i in enumerate(starts):
        j = starts[k + 1] if k + 1 < len(starts) else len(shots)
        a, b = spans[k] if len(spans) == len(starts) and spans[k] else (None, None)
        need = track.place_needs[k] if k < len(track.place_needs) else 0
        out.append(Place(i, j, int(need or 0), a, b))
    return out


def split_at(track, i: int) -> None:
    """Shot `i` starts a new position."""
    shots, now = track.sorted_shots(), places(track)
    if 0 < i < len(shots) and all(p.first != i for p in now):
        k = sum(p.first < i for p in now)
        track.place_needs = _needs(now)[:k] + [0] + _needs(now)[k:]
        track.place_starts = [shots[p] for p in sorted({p.first for p in now} | {i})]
        track.place_by_hand = True
        if pauses(track).get(i) in ("S", "T"):
            set_pause_only(track, i, "")


def join_at(track, i: int) -> None:
    """The position that shot `i` starts is one with the position before it."""
    shots, now = track.sorted_shots(), places(track)
    k = next((k for k, p in enumerate(now) if p.first == i and k), 0)
    if k:
        need = _needs(now)
        track.place_needs = need[:k - 1] + [need[k - 1] + need[k]] + need[k + 1:]
        track.place_starts = [shots[p.first] for q, p in enumerate(now) if q != k]
        track.place_by_hand = True


def say_before(track, i: int, kind: str) -> None:
    """What the user says the time before shot `i` was: one of PAUSES, or "F" for moving to a new position.

    The same answer once more takes it back. A reload can be made on the move, so it goes together with "F".
    """
    if not 0 < i < len(track.sorted_shots()):
        return
    if kind != "F":
        set_pause(track, i, "" if pauses(track).get(i) == kind else kind)
    elif any(p.first == i for p in places(track)):
        join_at(track, i)
    else:
        split_at(track, i)


def _needs(now: Sequence[Place]) -> List[int]:
    return [p.needed for p in now]


def need(track, k: int, n: int) -> None:
    row = _needs(places(track))
    row[k] = int(n)
    track.place_needs = row


# ------------------------------------------------------------------ where the time goes
def limit(*gaps: Sequence[float]) -> float:
    """Up to here two shots are a split, over it a transition. The same for everyone compared."""
    all_ = sorted(g for q in gaps for g in q)
    if not all_:
        return SPLIT_HI
    return min(SPLIT_HI, max(SPLIT_LO, 1.5 * median(all_[:max(1, (len(all_) + 1) // 2)])))


def is_split(gap: float, at: float, said: str = "") -> bool:
    """What the user has said goes before how long it was."""
    return said == "S" or said != "T" and gap <= at


TIMES = {"first": N_("First shot"), "split": N_("Splits"), "transition": N_("Transitions"), "move": N_("Between positions"),
         "reload": N_("Reloads standing"), "gun": N_("Weapon changes standing"), "jam": N_("Malfunctions")}


def gaps(track) -> List[float]:
    rel = track.rel_shots()
    return [b - a for a, b in zip([0.0] + rel, rel)]


def inner(track, now: Optional[Sequence[Place]] = None) -> List[float]:
    """The times between shots in the same position: no reloads, malfunctions or changes of weapon."""
    g, not_these = gaps(track), {i for i, k in before(track).items() if k in "RJG"}
    return [g[i] for p in (places(track) if now is None else now) for i in range(p.first + 1, p.last)
            if i not in not_these]


def sorts(track, now: Optional[Sequence[Place]] = None, at: Optional[float] = None) -> List[str]:
    """For each shot, what the time before it went to. Together they are the whole run.

    A reload on the way to the next position is part of the way: they would have moved in any case.
    """
    now = places(track) if now is None else now
    at = limit(inner(track, now)) if at is None else at
    starts = {p.first for p in now}
    said = before(track)
    return ["first" if i == 0 else "jam" if said.get(i) == "J" else "move" if i in starts
            else "reload" if said.get(i) == "R" else "gun" if said.get(i) == "G" else "split" if is_split(g, at, said.get(i, "")) else "transition"
            for i, g in enumerate(gaps(track))]


def totals(track, now=None, at=None) -> Dict[str, float]:
    out = dict.fromkeys(TIMES, 0.0)
    for g, k in zip(gaps(track), sorts(track, now, at)):
        out[k] += g
    return out


def _mean(v):
    return sum(v) / len(v) if v else None


def place_facts(track, p: Place, at: Optional[float] = None) -> dict:
    g, rel = gaps(track), track.rel_shots()
    at = limit(inner(track)) if at is None else at
    said = before(track)
    row = [(g[i], is_split(g[i], at, said.get(i, ""))) for i in range(p.first + 1, p.last) if said.get(i) not in ("R", "J", "G")]
    kinds = marks(track)[p.first:p.last]
    return {"shots": p.shots, "needed": p.needed, "extra": p.shots - p.needed if p.needed else None,
            "first": rel[p.first] - p.arrive if p.arrive is not None and p.arrive > 0 else None,
            "before": g[p.first],
            "shooting": rel[p.last - 1] - rel[p.first],
            "split": _mean([q for q, s in row if s]), "transition": _mean([q for q, s in row if not s]),
            "between": _mean([q for q, _ in row]),
            "leave": p.leave - rel[p.last - 1] if p.leave is not None and p.leave > rel[p.last - 1] else None,
            "kinds": {k: n for k, n in count(kinds).items() if n},
            "steel": sum(k == "S" for k in seen_as(track, marks(track))[p.first:p.last])}


# ------------------------------------------------------------------ what if
@dataclass
class WhatIf:
    """Changes to a run. Nothing changed gives the real one."""
    name: str = ""
    kinds: List[str] = field(default_factory=list)      # a kind for each shot; empty = as it was
    never: List[int] = field(default_factory=list)      # shots that were not fired
    split_pct: float = 0.0                              # faster by, in per cent
    transition_pct: float = 0.0
    move_s: float = 0.0                                 # faster by, in seconds, each time
    first_s: float = 0.0
    reload_s: float = 0.0                               # each reload standing still
    gun_s: float = 0.0                                  # each change of weapon standing still
    aim_s: float = 0.0                                  # sooner, each time the aim is on a new target
    no_jam: bool = False                                # the malfunctions never happened
    no_shoot: int = 0                                   # more or fewer than there were
    procedurals: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "WhatIf":
        return WhatIf(**{k: v for k, v in d.items() if k in WhatIf.__dataclass_fields__})


class Bench:
    """Works out changed runs. Made once for a track, asked many times."""

    def __init__(self, track):
        self.track, self.sh = track, track.shooter
        self.places = places(track)
        self.kinds = filled(track)
        self.guessed = any(not k for k in marks(track)) and any(self.kinds)
        self.gaps, self.sorts = gaps(track), sorts(track, self.places)
        self.starts = {p.first for p in self.places}
        rest = inner(track, self.places)
        from . import aimed                                     # it uses this module
        self.held = aimed.first_ones(track)
        self.usual = median(rest) if rest else 0.5              # between two shots when nothing goes wrong
        self.time = track.result_time()
        self.points = max(float(self.sh.score), 0.0)
        # the points as scored, unrounded and below zero too, so that a better run really shows it
        self.base = self.points if self.points > 0 or not any(self.kinds) else min(0.0, scoring.ipsc_points(self.sh))

    def run(self, w: WhatIf) -> Tuple[float, float, float]:
        """(points, time, hit factor)."""
        kinds = w.kinds if len(w.kinds) == len(self.kinds) else self.kinds
        never = {i for i in w.never if 0 <= i < len(self.gaps)}
        pts = self.base - 10.0 * (w.procedurals + w.no_shoot)
        saved = 0.0
        for i, (g, k) in enumerate(zip(self.gaps, self.sorts)):
            pts += (0.0 if i in never else value(self.sh, kinds[i])) - value(self.sh, self.kinds[i])
            if i in never:
                # Without it the next one comes that much sooner. The first one in a position is
                # where they start shooting, so there it is the time to the next that goes.
                j = i + 1
                if i not in self.starts:
                    saved += g
                elif j < len(self.gaps) and j not in self.starts and j not in never:
                    saved += self.gaps[j]
                continue
            less = {"first": min(w.first_s, g), "move": min(w.move_s, g), "split": g * w.split_pct / 100,
                      "transition": g * w.transition_pct / 100, "reload": min(w.reload_s, g), "gun": min(w.gun_s, g),
                      "jam": max(0.0, g - self.usual) if w.no_jam else 0.0}[k]
            saved += min(g, less + min(w.aim_s, self.held.get(i, 0.0)))
        t = max(0.1, self.time - saved)
        pts = max(0.0, pts)
        return pts, t, (0.0 if self.sh.dq else pts / t)

    def real(self) -> Tuple[float, float, float]:
        return self.run(WhatIf())

    def ideas(self) -> List[Tuple[str, WhatIf, float]]:
        """Single changes worth knowing about, the one that gives most first."""
        k, n = self.kinds, count(self.kinds)
        few = lambda q, one, more: one if q == 1 else more.format(q)            # noqa: E731
        out = []

        def add(name, **kw):
            out.append((name, WhatIf(name=name, **kw)))
        if n["C"]:
            add(few(n["C"], _tr("Alpha instead of the charlie"), _tr("Alpha instead of all {} charlies")),
                kinds=["A" if q == "C" else q for q in k])
        if n["D"]:
            add(few(n["D"], _tr("Alpha instead of the delta"), _tr("Alpha instead of all {} deltas")),
                kinds=["A" if q == "D" else q for q in k])
        if n["M"]:
            add(few(n["M"], _tr("Alpha instead of the miss"), _tr("Alpha instead of all {} misses")),
                kinds=["A" if q == "M" else q for q in k])
        if n["X"]:
            add(few(n["X"], _tr("Without the extra shot"), _tr("Without the {} extra shots")),
                never=[i for i, q in enumerate(k) if q == "X"])
        if self.sh.no_shoot:
            add(few(self.sh.no_shoot, _tr("Without the no-shoot"), _tr("Without the {} no-shoots")), no_shoot=-self.sh.no_shoot)
        if self.sh.procedurals:
            add(few(self.sh.procedurals, _tr("Without the procedural"), _tr("Without the {} procedurals")),
                procedurals=-self.sh.procedurals)
        if "split" in self.sorts:
            add(_tr("10 % faster splits"), split_pct=10)
        if "transition" in self.sorts:
            add(_tr("10 % faster transitions"), transition_pct=10)
        if "move" in self.sorts:
            add(_tr("0.3 s faster each time you change position"), move_s=0.3)
        n_rel = self.sorts.count("reload")
        if n_rel:
            add(few(n_rel, _tr("0.3 s faster reload"), _tr("0.3 s faster on each of {} reloads")), reload_s=0.3)
        n_gun = self.sorts.count("gun")
        if n_gun:
            add(few(n_gun, _tr("0.3 s faster weapon change"), _tr("0.3 s faster on each of {} weapon changes")), gun_s=0.3)
        if "jam" in self.sorts:
            add(few(self.sorts.count("jam"), _tr("Without the malfunction"), _tr("Without the {} malfunctions")), no_jam=True)
        add(_tr("0.2 s faster first shot"), first_s=0.2)
        if self.held:
            add(_tr("0.05 s sooner once the aim is on a new target"), aim_s=0.05)
        was = self.real()[2]
        rows = [(name, w, self.run(w)[2] - was) for name, w in out]
        return sorted((r for r in rows if r[2] > 1e-6), key=lambda r: -r[2])

    def worth(self) -> Dict[str, float]:
        """What things cost in seconds at this hit factor."""
        hf = self.real()[2]
        if hf <= 0:
            return {}
        a, c, d = scoring.hit_values(self.sh)
        return {"C": (a - c) / hf, "D": (a - d) / hf, "M": (a + 10) / hf, "N": 10 / hf}

    def standing(self, hf: float) -> Tuple[Optional[float], int, int]:
        """(stage per cent, place, out of) in the division, when everyone's hit factor is known."""
        field_ = [float(v) for v in self.sh.stage_field]
        best = max(field_ + [float(self.sh.stage_best_hf or 0.0)] + [0.0])
        best = max(best, hf) if field_ else best
        pct = min(100.0, 100.0 * hf / best) if best > 0 else None
        return pct, (1 + sum(v > hf + 1e-6 for v in field_)) if field_ else 0, len(field_) + 1 if field_ else 0
