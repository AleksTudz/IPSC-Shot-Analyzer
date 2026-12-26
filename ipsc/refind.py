"""Start again from another moment, when following the shooter from the first one went wrong.

A shooter in dark clothes is easily lost in a sprint: they look like their own shadow, and the RO
running after them does not. Standing still in the bay they are easy, and from there they can be
followed back through that same sprint. So when the line breaks, everybody in the picture some
time after the break is followed back to the first moment, and whoever ends up where the shooter
stood is the shooter. Nothing here runs when the first try went well.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np

from .i18n import tr as _tr
from . import applog, autofind, follow, people

AFTER = tuple(np.arange(2.0, 8.1, 0.5))   # where to look for them, in seconds from when they were lost
LOOKS = 16              # at most this many people are followed back before giving up
FASTER = 1.3            # this much faster than whoever was picked, or it is not a clear case


def _middle(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def _apart(p, b, aspect) -> float:
    """From a point to the middle of a box, in box heights."""
    x, y = _middle(b)
    return float(np.hypot((p[0] - x) * aspect, p[1] - y) / max(1e-3, b[3]))


def _at(trace, t, slack=0.25):
    q = min(trace, key=lambda r: abs(r[0] - t), default=None)
    return q if q is not None and abs(q[0] - t) <= slack else None


def lost_for(trace, lo: float, hi: float) -> float:
    """How much of lo..hi the trace has nothing to show for."""
    if not trace:
        return hi - lo
    return (sum(b - a for a, b in follow.breaks(trace))
            + max(0.0, trace[0][0] - lo) + max(0.0, hi - trace[-1][0]))


def _everybody(path, moments, crowd, progress=None, not_at=(), near=None):
    """Everybody seen at any of these moments, as (moment, box): first the view of each of them
    closest to when the shooter was lost, then the clearest one. `not_at` is where not to look, and
    whoever stands closest to `near` comes first.

    Somebody in dark clothes is recognised in one frame and not in the next, so one look is not
    enough; and the shorter the way back, the less there is to go wrong on it.
    """
    met: List[List[tuple]] = []                 # (how sure, moment, box), a list for every place somebody stood
    for k, m in enumerate(moments):
        if progress:
            progress(0.3 * k / len(moments), _tr("Looking for the shooter at other moments"))
        for q in autofind.people_at(path, m, crowd):
            if q["person"] < 0.3 or any(_same_place(b, q["box"]) for b in not_at):
                continue
            place = next((o for o in met if _same_place(o[0][2], q["box"])), None)
            if place is None:
                met.append(place := [])
            place.append((q["person"], m, q["box"]))
    clearest = [max(o, key=lambda v: v[0]) for o in met]
    first = [o[0] for o in met]                 # the moments come in order, the closest one first
    if near is not None:
        order = sorted(range(len(met)), key=lambda k: _apart(near, first[k][2], 1.0))
        first, clearest = [first[k] for k in order], [clearest[k] for k in order]
    return [(m, b) for _, m, b in first + [c for v, c in zip(first, clearest) if v is not c]]


def _same_place(a, b) -> bool:
    (ax, ay), (bx, by) = _middle(a), _middle(b)
    return abs(ax - bx) < 0.5 * a[2] and abs(ay - by) < 0.35 * a[3]


def from_elsewhere(path: str, t: float, box, trace, lo: float, hi: float, crowd: dict, aspect: float,
                   duration: float, progress=None) -> Optional[Tuple[list, list]]:
    """A better trace of the person in `box` at t, as (trace, sizes), or None to keep the first."""
    if not crowd or people.close_detector() is None:
        return None
    breaks = follow.breaks(trace)
    first = min((b for b in breaks if b[0] >= t), default=None)
    before = max((b for b in breaks if b[1] <= t), default=None)
    lost = _at(trace, first[0] if first else before[1]) if first or before else None
    if not breaks:
        return None
    # The line may have slid over to somebody else some time before it broke, so the seconds after
    # the click are looked at too, and not only those after the break.
    moments = [t + d for d in AFTER]
    moments += [first[0] + d for d in AFTER if first[0] > t + 2] if first else []
    moments += [before[1] - d for d in AFTER] if before else []
    moments = [m for m in moments if max(0.3, lo) <= m <= min(hi, duration - 0.3) and abs(m - t) > 1.0]
    if not moments:
        return None
    was = lost_for(trace, lo, hi)
    beside = [q["box"] for q in autofind.people_at(path, t, crowd)]
    n = 0
    def candidates():
        if crowd.get("ran"):
            yield crowd["ran"]                  # who the search already found to have run
        # Whoever stands where somebody else stood when the shooter was picked, is that somebody. And
        # the shooter still where they were picked has nothing new to tell.
        yield from _everybody(path, moments, crowd, progress,
                              [box] + [o for o in beside if _apart(_middle(o), box, aspect) > 1.5],
                              lost and lost[1:3])
    for m, b in candidates():
        if n >= LOOKS:
            break
        n += 1
        if progress:
            progress(min(0.99, 0.3 + 0.7 * n / LOOKS), _tr("The shooter was lost for a while. Looking for them from another moment"))
        back, _ = follow.follow(path, max(0.0, min(m, t) - 0.3), min(duration, max(m, t) + 0.3), b, m)
        end = _at(back, t)
        if end is None or not _unbroken(back, m, t):
            continue                            # lost on the way, so there is no telling who that is
        off = _apart(end[1:3], box, aspect)
        if off > 0.4 or any(_apart(end[1:3], o, aspect) < 0.7 * off and _apart(_middle(o), box, aspect) > 0.3
                            for o in beside):
            continue                            # somebody else's way here
        sizes: list = []
        whole, _ = follow.follow(path, lo, hi, b, m, progress=progress, sizes=sizes)
        end, now = _at(whole, t), lost_for(whole, lo, hi)
        applog.step("from another moment", at=f"{m:.2f}", off=f"{off:.2f}", lost=f"{was:.1f}->{now:.1f}")
        if end is not None and _apart(end[1:3], box, aspect) <= 0.4 and now < was - 0.2:
            return whole, sizes
    return None


def who_ran(path: str, who: dict, crowd: dict, aspect: float, duration: float,
            progress=None) -> Optional[dict]:
    """Who to follow instead, when something that is not a person clearly outran `who`.

    That something is nearly always the shadow of somebody the search could not tell from it.
    Everybody there a few seconds later is followed back through that sprint, and timed.
    """
    if not crowd or people.close_detector() is None:
        return None
    fast = [q for q in who.get("others", []) if q["person"] < 0.25 and q["speed"] > FASTER * who["speed"]]
    if not fast:
        return None
    shadow = max(fast, key=lambda q: q["speed"])
    at = shadow["at"]
    w = crowd.get("shape", (540, 960))[1]
    best = None
    # Whoever stands in the same place before the sprint and after it is not the one who ran.
    stayed = [q["box"] for q in autofind.people_at(path, max(0.0, at - 2.5), crowd) if q["person"] >= 0.3]
    for n, (m, b) in enumerate(_everybody(path, [at + d for d in AFTER if at + d < duration - 0.3], crowd, progress,
                                          stayed)):
        if n >= LOOKS:
            break
        if progress:
            progress(min(0.99, 0.3 + 0.7 * n / LOOKS), _tr("Something was faster than anyone recognised. Checking who it belongs to"))
        back, _ = follow.follow(path, max(0.0, at - 1.5), min(duration, m + 0.3), b, m)
        if not _unbroken(back, m, at - 0.8):
            continue
        p = np.array([(q[0], q[1] * w, q[2] * w / aspect) for q in back])
        speed, when = autofind._top_speed(p)
        applog.step("ran", at=f"{when:.2f}", speed=f"{speed:.0f}", seen=f"{m:.2f}", box=f"{b[0]:.2f},{b[1]:.2f}")
        if best is None or speed > best["speed"]:
            best = {"t": m, "box": b, "speed": speed, "at": when, "person": 1.0}
        if best is not None and best["speed"] >= 0.9 * shadow["speed"]:
            break                               # as fast as the shadow: nobody else can be it
    if best is None or best["speed"] < FASTER * who["speed"]:
        return None
    crowd["ran"] = (best["t"], best["box"])
    return {**best, "next": who["speed"], "others": [who] + who.get("others", [])}


def _unbroken(trace, a: float, b: float) -> bool:
    """Whether somebody was followed all the way between these two moments, without losing them."""
    a, b = min(a, b), max(a, b)
    return bool(_at(trace, a) and _at(trace, b)) and not any(x < b and y > a for x, y in follow.breaks(trace))
