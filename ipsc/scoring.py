"""Scoring rules per sport and the library of metrics that overlay elements can show.

Hit-factor sports (IPSC, USPSA, SRA): points / time, higher wins.
  A = 5, C = 4 (major) / 3 (minor), D = 2 (major) / 1 (minor), Mike, No-shoot, Procedural = -10 each.
IDPA (time-plus): final = raw time + points down (1 s each) + PE x 3 s + HNT x 5 s + FTDR x 20 s,
  -0 = 0, -1 = 1, -3 = 3, miss = 5 points down. Lower wins.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import mean
from typing import Callable, Dict, List, Optional

SPORTS = ["IPSC", "USPSA", "IDPA", "SRA", "DMR"]
HIT_FACTOR_SPORTS = {"IPSC", "USPSA", "SRA"}
POINTS_SPORTS = {"DMR"}          # highest score wins, and it is points, not a hit factor

DIVISIONS = {
    "IPSC": ["Open", "Standard", "Optics", "Production", "Production Optics", "Classic", "Revolver",
             "PCC Optics", "PCC Iron", "Mini Rifle", "Rifle Semi-Auto Open", "Rifle Semi-Auto Standard",
             "Shotgun Standard", "Shotgun Open"],
    "USPSA": ["Open", "Limited", "Limited Optics", "Carry Optics", "Production", "Single Stack", "Revolver",
              "PCC", "Limited 10"],
    "IDPA": ["SSP", "ESP", "CDP", "CCP", "REV", "BUG", "CO", "PCC", "Limited", "Optics"],
    "SRA": ["Pistol", "Rifle", "Shotgun", "Sniper"],
    # SDSSF DMR 2024 ed. 1.1. The rulebook writes these out in full ("Semi-Automatic Open
    # Division"); match results use the short forms, so those are what appear here and on the result
    # screen. Semi-auto and bolt are separate divisions throughout - the earlier single "Open" was
    # wrong. Service Rifle is open to active MIL/LEO only.
    "DMR": ["SA Open", "Bolt Open", "5.56 SA", "5.56 SA LPVO", "7.62 SA",
            "22LR SA", "22LR Bolt", "Magnum SA", "Magnum Bolt",
            "SR 5.56 SA", "SR 7.62 SA", "SR 7.62 Bolt", "SR 12.7 SA", "SR 12.7 Bolt"],
}
CLASSES = {
    "IPSC": ["", "Grand Master", "Master", "A", "B", "C", "D"],
    "USPSA": ["", "GM", "M", "A", "B", "C", "D", "U"],
    "IDPA": ["", "DM", "MA", "EX", "SS", "MM", "NV", "UN"],
    "SRA": ["", "A", "B", "C"],
    # DMR: results carry a Cls column but it was empty in the stage this was checked against, and
    # the rulebook defines no classes. Left open rather than inventing a set - the field is editable.
    "DMR": [""],
}

# Who the competitor is entered as, which is a different thing from how well they shoot. Note IDPA
# uses SS for Sharpshooter, a classification, where everyone else uses it for Super Senior.
CATEGORIES = {
    "IPSC": ["", "Lady", "Junior", "Senior", "Super Senior"],
    "USPSA": ["", "Lady", "Junior", "Senior", "Super Senior", "Military", "Law Enforcement"],
    "IDPA": ["", "Lady", "Junior", "Senior", "Distinguished Senior"],
    "SRA": ["", "Lady", "Junior", "Senior", "Super Senior"],
    "DMR": ["", "Lady", "Junior", "Senior", "Super Senior"],
}

# what results print in the Cat column
CAT_SHORT = {"Lady": "L", "Junior": "J", "Senior": "S", "Super Senior": "SS",
             "Distinguished Senior": "DS", "Military": "MIL", "Law Enforcement": "LEO"}


def cat_short(name: str) -> str:
    return CAT_SHORT.get(name, name)


def is_hit_factor(sport: str) -> bool:
    return sport in HIT_FACTOR_SPORTS


def hit_values(sh) -> tuple:
    """What an A, a C and a D are worth, which depends on the power factor."""
    return (5.0, 4.0, 2.0) if (sh.power_factor or "Minor").lower() == "major" else (5.0, 3.0, 1.0)


def ipsc_points(sh) -> float:
    a, c, d = hit_values(sh)
    return (sh.alpha * a + sh.charlie * c + sh.delta * d
            - 10 * (sh.mike + sh.no_shoot + sh.procedurals))


def idpa_points_down(sh) -> int:
    return sh.idpa_down1 * 1 + sh.idpa_down3 * 3 + sh.idpa_miss * 5


def idpa_penalty_seconds(sh) -> float:
    return idpa_points_down(sh) * 1.0 + sh.idpa_pe * 3.0 + sh.idpa_hnt * 5.0 + sh.idpa_ftdr * 20.0


def is_points(sport: str) -> bool:
    """Scored on points, highest wins - DMR. Not a hit factor, not a time."""
    return sport in POINTS_SPORTS


# --- DMR (SDSSF) ----------------------------------------------------------
PAR_STEP = 0.1          # par-time points are awarded in tenths, as match results show them


def dmr_hit_points(sh) -> float:
    """A point a hit, less no-shoot impacts, rounds over the limit, and any deductions given."""
    return (int(sh.dmr_hits) - int(sh.dmr_no_shoots) - int(sh.dmr_excess)
            - float(getattr(sh, "dmr_deductions", 0.0) or 0.0))


def dmr_time_points(track, limit: float, factor: float) -> float:
    """Par-time points: seconds left on the clock times the factor, on a clean stage only.

    Rounded to a tenth. A real stage - 20.00 s par, times of 15.15 / 18.25 / 18.65 / 19.95 - was
    scored 0.2 / 0.1 / 0.1 / 0.0, which only comes out if the product is rounded; unrounded it would
    have read 0.2425 and the published score would have been 8.24 rather than 8.20.

    Going over the round limit forfeits these points as well (9.4.6), which is why dmr_excess
    blocks them here.
    """
    sh = track.shooter
    if not sh.dmr_all_hit or sh.dmr_excess or limit <= 0 or factor <= 0:
        return 0.0
    t = track.result_time()
    if t <= 0 or t >= limit:
        return 0.0
    return round((limit - t) * float(factor) / PAR_STEP) * PAR_STEP


def dmr_score(track, limit: float = 0.0, factor: float = 1.0) -> float:
    return dmr_hit_points(track.shooter) + dmr_time_points(track, limit, factor)


def final_score(track, sport: str, limit: float = 0.0, factor: float = 1.0) -> float:
    """HF for hit-factor sports, points for DMR, final time for IDPA."""
    if is_hit_factor(sport):
        return track.hit_factor()
    if is_points(sport):
        return dmr_score(track, limit, factor)
    t = track.result_time()
    return t + idpa_penalty_seconds(track.shooter) if t > 0 else 0.0


def better(a: float, b: float, sport: str) -> bool:
    if is_hit_factor(sport) or is_points(sport):
        return a > b
    return 0 < a < b or b <= 0 < a


# ---------------------------------------------------------------------------
# metrics
# ---------------------------------------------------------------------------
@dataclass
class Ctx:
    track: object
    st: object            # overlay.HudState at the current moment
    sport: str
    stage: str = ""
    min_shots: int = 0        # what the stage requires; 0 = not entered
    dmr_limit: float = 0.0    # DMR stage time limit, seconds
    dmr_factor: float = 1.0   # DMR points per second remaining

    @property
    def sh(self):
        return self.track.shooter


def fired_count(ctx) -> int:
    """Rounds the shooter actually put downrange.

    The hand-entered Rounds figure wins when there is one. It is the shooter's own statement of what
    they fired, and detection still misses shots: entering 32 and seeing 28 on the result screen is
    wrong whatever the detector found.

    This is the FIRED count and is unrelated to the stage minimum, which is a caption that changes
    no figure on the screen.
    """
    return int(getattr(ctx.sh, "rounds_fired", 0) or 0) or len(ctx.st.rel)


def makeups(ctx):
    """(fired, minimum, difference), or None when the stage has no minimum entered."""
    low = int(getattr(ctx, "min_shots", 0) or 0)
    if low <= 0:
        return None
    fired = fired_count(ctx)
    return fired, low, fired - low


def makeup_text(ctx) -> str:
    m = makeups(ctx)
    if m is None:
        return "-"
    _, _, d = m
    return f"+{d}" if d > 0 else ("NONE" if d == 0 else f"{d}")


def _t(v, d=2):
    return "-" if v is None else f"{v:.{d}f}"


def _body(ctx, live=True):
    splits = ctx.st.splits if live else ctx.st.all_splits
    return splits[1:]


@dataclass
class Metric:
    key: str
    label: str
    group: str
    fn: Callable[[Ctx], str]
    live: bool = False                 # changes during the run
    sports: Optional[set] = None       # None = all sports
    unit: str = ""


def _m(key, label, group, fn, live=False, sports=None, unit=""):
    return Metric(key, label, group, fn, live, sports, unit)


HF = HIT_FACTOR_SPORTS
METRICS: Dict[str, Metric] = {m.key: m for m in [
    # live – timing
    _m("run_time", "RUN TIME", "Live timing", lambda c: f"{c.st.clock:.3f}", True, unit="s"),
    _m("shots", "SHOTS", "Live timing", lambda c: str(len(c.st.fired)), True),
    _m("shots_of_total", "SHOTS", "Live timing", lambda c: f"{len(c.st.fired)}/{len(c.st.rel)}", True),
    _m("shot_time", "SHOT TIME", "Live timing", lambda c: _t(c.st.last, 3), True, unit="s"),
    _m("split", "LAST SPLIT", "Live timing", lambda c: _t(c.st.split), True, unit="s"),
    _m("draw", "DRAW / FIRST SHOT", "Live timing", lambda c: _t(c.st.fired[0] if c.st.fired else None), True,
       unit="s"),
    _m("fastest_split_live", "FASTEST SPLIT", "Live timing", lambda c: _t(min(_body(c)) if _body(c) else None),
       True, unit="s"),
    _m("avg_split_live", "AVG SPLIT", "Live timing", lambda c: _t(mean(_body(c)) if _body(c) else None), True,
       unit="s"),
    _m("shots_per_sec", "SHOTS / SEC", "Live timing",
       lambda c: f"{len(c.st.fired) / c.st.clock:.2f}" if c.st.clock > 0.2 and c.st.fired else "-", True),
    # stage result – any sport
    _m("official_time", "OFFICIAL TIME", "Result", lambda c: f"{c.track.result_time():.2f}", unit="s"),
    _m("shots_fired", "SHOTS FIRED", "Result", lambda c: str(fired_count(c))),
    _m("min_shots", "MINIMUM SHOTS", "Result",
       lambda c: str(c.min_shots) if getattr(c, "min_shots", 0) else "-"),
    _m("shots_of_min", "SHOTS FIRED / REQUIRED", "Result",
       lambda c: f"{fired_count(c)} / {c.min_shots}" if getattr(c, "min_shots", 0) else str(fired_count(c))),
    _m("makeups", "MAKE-UP SHOTS", "Result", makeup_text),
    _m("first_shot", "FIRST SHOT", "Result", lambda c: _t(c.st.all_splits[0] if c.st.all_splits else None), unit="s"),
    _m("fastest_split", "FASTEST SPLIT", "Result", lambda c: _t(min(_body(c, False)) if _body(c, False) else None),
       unit="s"),
    _m("average_split", "AVERAGE SPLIT", "Result",
       lambda c: _t(mean(_body(c, False)) if _body(c, False) else None), unit="s"),
    _m("longest_split", "LONGEST SPLIT", "Result", lambda c: _t(max(_body(c, False)) if _body(c, False) else None),
       unit="s"),
    # hit factor sports
    _m("hit_factor", "HIT FACTOR", "IPSC / USPSA / SRA", lambda c: f"{c.track.hit_factor():.4f}", sports=HF),
    _m("points", "POINTS", "IPSC / USPSA / SRA", lambda c: f"{c.sh.score:g}", sports=HF),
    _m("max_points", "POINTS POSSIBLE", "IPSC / USPSA / SRA", lambda c: str(5 * c.sh.scored_rounds), sports=HF),
    _m("points_pct", "POINTS %", "IPSC / USPSA / SRA",
       lambda c: f"{100 * c.sh.score / (5 * c.sh.scored_rounds):.1f}%" if c.sh.scored_rounds else "-", sports=HF),
    _m("alpha", "ALPHA", "IPSC / USPSA / SRA", lambda c: str(c.sh.alpha), sports=HF),
    _m("charlie", "CHARLIE", "IPSC / USPSA / SRA", lambda c: str(c.sh.charlie), sports=HF),
    _m("delta", "DELTA", "IPSC / USPSA / SRA", lambda c: str(c.sh.delta), sports=HF),
    _m("mike", "MIKE", "IPSC / USPSA / SRA", lambda c: str(c.sh.mike), sports=HF),
    _m("no_shoot", "NO-SHOOT", "IPSC / USPSA / SRA", lambda c: str(c.sh.no_shoot), sports=HF),
    _m("procedurals", "PROCEDURALS", "IPSC / USPSA / SRA", lambda c: str(c.sh.procedurals), sports=HF),
    _m("acdm", "A / C / D / M", "IPSC / USPSA / SRA",
       lambda c: f"{c.sh.alpha}/{c.sh.charlie}/{c.sh.delta}/{c.sh.mike}", sports=HF),
    _m("alpha_pct", "ALPHA %", "IPSC / USPSA / SRA",
       lambda c: f"{100 * c.sh.alpha / c.sh.scored_rounds:.0f}%" if c.sh.scored_rounds else "-", sports=HF),
    _m("hits", "HITS", "IPSC / USPSA / SRA", lambda c: f"{c.sh.hits}/{c.sh.scored_rounds}", sports=HF),
    _m("power_factor", "POWER FACTOR", "IPSC / USPSA / SRA", lambda c: (c.sh.power_factor or "").upper(), sports=HF),
    # DMR (SDSSF)
    _m("dmr_final", "STAGE SCORE", "DMR",
       lambda c: f"{dmr_score(c.track, c.dmr_limit, c.dmr_factor):.2f}", sports={"DMR"}),
    _m("dmr_points", "POINTS", "DMR", lambda c: f"{dmr_hit_points(c.sh):g}", sports={"DMR"}),
    _m("dmr_time_bonus", "PAR-TIME POINTS", "DMR",
       lambda c: f"+{dmr_time_points(c.track, c.dmr_limit, c.dmr_factor):.2f}", sports={"DMR"}),
    _m("dmr_hits", "HITS", "DMR", lambda c: str(c.sh.dmr_hits), sports={"DMR"}),
    _m("dmr_no_shoots", "NO-SHOOTS", "DMR", lambda c: str(c.sh.dmr_no_shoots), sports={"DMR"}),
    _m("dmr_excess", "EXCESS ROUNDS", "DMR", lambda c: str(c.sh.dmr_excess), sports={"DMR"}),
    _m("category", "CATEGORY", "Shooter", lambda c: cat_short(getattr(c.sh, "category", "")) or "-"),
    _m("dmr_deductions", "DEDUCTIONS", "DMR",
       lambda c: f"{float(getattr(c.sh, 'dmr_deductions', 0.0) or 0.0):g}", sports={"DMR"}),
    _m("dmr_limit", "PAR TIME", "DMR",
       lambda c: f"{c.dmr_limit:.0f}" if c.dmr_limit else "-", sports={"DMR"}, unit="s"),
    _m("dmr_left", "TIME LEFT", "DMR",
       lambda c: (f"{max(0.0, c.dmr_limit - c.track.result_time()):.2f}"
                  if c.dmr_limit and c.track.result_time() > 0 else "-"), sports={"DMR"}, unit="s"),
    # IDPA
    _m("idpa_final", "FINAL SCORE", "IDPA", lambda c: f"{final_score(c.track, 'IDPA'):.2f}", sports={"IDPA"},
       unit="s"),
    _m("raw_time", "RAW TIME", "IDPA", lambda c: f"{c.track.result_time():.2f}", sports={"IDPA"}, unit="s"),
    _m("points_down", "POINTS DOWN", "IDPA", lambda c: str(idpa_points_down(c.sh)), sports={"IDPA"}),
    _m("idpa_penalties", "PENALTIES", "IDPA", lambda c: f"+{idpa_penalty_seconds(c.sh):.0f}", sports={"IDPA"},
       unit="s"),
    _m("idpa_zeros", "DOWN 0", "IDPA", lambda c: str(c.sh.idpa_down0), sports={"IDPA"}),
    _m("idpa_ones", "DOWN 1", "IDPA", lambda c: str(c.sh.idpa_down1), sports={"IDPA"}),
    _m("idpa_threes", "DOWN 3", "IDPA", lambda c: str(c.sh.idpa_down3), sports={"IDPA"}),
    _m("idpa_miss", "MISSES", "IDPA", lambda c: str(c.sh.idpa_miss), sports={"IDPA"}),
    _m("pe", "PROCEDURAL ERRORS", "IDPA", lambda c: str(c.sh.idpa_pe), sports={"IDPA"}),
    _m("hnt", "HITS NON-THREAT", "IDPA", lambda c: str(c.sh.idpa_hnt), sports={"IDPA"}),
    _m("ftdr", "FTDR", "IDPA", lambda c: str(c.sh.idpa_ftdr), sports={"IDPA"}),
    # shooter / stage info
    _m("name", "SHOOTER", "Info", lambda c: c.sh.name().upper()),
    _m("full_name", "NAME", "Info", lambda c: f"{c.sh.first_name} {c.sh.last_name}".strip().upper()),
    _m("club", "CLUB", "Info", lambda c: (c.sh.club or "").upper()),
    _m("division", "DIVISION", "Info", lambda c: (c.sh.discipline or "").upper()),
    _m("classification", "CLASS", "Info", lambda c: (c.sh.classification or "-").upper()),
    _m("sport", "SPORT", "Info", lambda c: c.sport),
    _m("stage", "STAGE", "Info", lambda c: (c.stage or "").upper()),
]}


def metrics_for(sport: str) -> List[Metric]:
    return [m for m in METRICS.values() if m.sports is None or sport in m.sports]


def value(key: str, ctx: Ctx) -> str:
    m = METRICS.get(key)
    if m is None:
        return ""
    if m.sports is not None and ctx.sport not in m.sports:
        return "-"
    try:
        return m.fn(ctx)
    except Exception:
        return "-"


def label(key: str) -> str:
    m = METRICS.get(key)
    return m.label if m else key.upper()


def fill_placeholders(text: str, ctx: Ctx) -> str:
    """'{name} – {club}' style text with any metric key in braces."""
    out = text
    for k in METRICS:
        tok = "{" + k + "}"
        if tok in out:
            out = out.replace(tok, value(k, ctx))
    return out
