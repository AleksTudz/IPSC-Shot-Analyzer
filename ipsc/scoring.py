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

from . import applog
from .i18n import N_, vt as _vt

SPORTS = ["IPSC", "USPSA", "IDPA", "SRA", "DMR"]
HIT_FACTOR_SPORTS = {"IPSC", "USPSA", "SRA"}
POINTS_SPORTS = {"DMR"}          # highest score wins, and it is points, not a hit factor

# The disciplines of each sport and their divisions, from the sports' own rulebooks. What stands first is what the
# names begin with. The usual one goes without, and the others say what they are, since "Open" on a result card would
# otherwise mean a pistol.
DISCIPLINES = {
    # ipsc.org
    "IPSC": {
        "Handgun": ("", ["Open", "Standard", "Optics", "Production", "Production Optics", "Classic", "Revolver"]),
        "PCC": ("PCC ", ["PCC Optics", "PCC Iron"]),
        "Rifle": ("Rifle ", ["Rifle Semi-Auto Open", "Rifle Semi-Auto Standard", "Rifle Manual Action Contemporary",
                             "Rifle Manual Action Bolt"]),
        "Shotgun": ("Shotgun ", ["Shotgun Open", "Shotgun Modified", "Shotgun Standard", "Shotgun Standard Manual"]),
        "Mini Rifle": ("Mini Rifle ", ["Mini Rifle Open", "Mini Rifle Standard"]),
        ".22LR Handgun": (".22LR ", [".22LR Open", ".22LR Standard", ".22LR Classic"]),
        "Action Air Handgun": ("AA Handgun ", ["AA Handgun Open", "AA Handgun Standard", "AA Handgun Classic",
                                               "AA Handgun Production", "AA Handgun Production Optics"]),
        "Action Air Rifle": ("AA Rifle ", ["AA Rifle Semi-Auto Open", "AA Rifle Semi-Auto Standard"]),
        "Action Air PCC": ("AA PCC ", ["AA PCC Optics", "AA PCC Iron"]),
    },
    # Competition Rules 2026, appendix D1-D9, and Rifle, Shotgun & Multigun Rules 2026, appendix D1-D6
    "USPSA": {
        "Handgun": ("", ["Open", "Limited", "Limited Optics", "Carry Optics", "Production", "Single Stack", "Revolver",
                         "Limited 10"]),
        "PCC": ("", ["PCC"]),
        "Rifle, Shotgun & Multigun": ("Multigun ", ["Multigun Open", "Multigun Tactical", "Multigun Limited",
                                                    "Multigun Heavy Metal Tactical", "Multigun Heavy Metal Limited",
                                                    "Multigun Modified"]),
    },
    # Rulebook 2026, 8.1.1.1
    "IDPA": {
        "Handgun": ("", ["SSP", "ESP", "CDP", "CCP", "CO", "REV", "BUG"]),
        "PCC": ("", ["PCC"]),
    },
    # Divisions are for the whole match here, with all its weapons. Military is in the international rules, TST in the
    # Finnish ones (RESUL 8.1). TTS is how the sport is shot in the Swedish Armed Forces, by calibre.
    "SRA": {
        "SRA": ("", ["Standard", "Open", "Military", "TST"]),
        "TTS": ("TTS ", ["TTS 5.56", "TTS 7.62", "TTS Open"]),
    },
    # SDSSF DMR 2024 ed. 1.1, 6.6, with the LPVO divisions from the amendments of 2026-02-23. The rulebook writes these
    # out in full ("Semi-Automatic Open Division"); match results use the short forms, so those are what appear here and
    # on the result screen. Semi-auto and bolt are separate divisions throughout. Service Rifle is open to active
    # MIL/LEO only.
    "DMR": {
        "Open": ("", ["SA Open", "Bolt Open"]),
        "5.56": ("5.56 ", ["5.56 SA", "5.56 SA LPVO"]),
        "7.62": ("7.62 ", ["7.62 SA", "7.62 SA LPVO"]),
        "22LR": ("22LR ", ["22LR SA", "22LR SA LPVO", "22LR Bolt"]),
        "Magnum": ("Magnum ", ["Magnum SA", "Magnum Bolt"]),
        "Service Rifle": ("SR ", ["SR 5.56 SA", "SR 7.62 SA", "SR 7.62 Bolt", "SR 12.7 SA", "SR 12.7 Bolt"]),
    },
}
# the ones with a name in every language. The others are written as the rulebooks do.
DISCIPLINE_LABELS = {"Handgun": N_("Handgun"), "PCC": N_("PCC"), "Rifle": N_("Rifle"), "Shotgun": N_("Shotgun"),
                     "Mini Rifle": N_("Mini Rifle"), ".22LR Handgun": N_(".22LR Handgun"),
                     "Action Air Handgun": N_("Action Air Handgun"), "Action Air Rifle": N_("Action Air Rifle"),
                     "Action Air PCC": N_("Action Air PCC"),
                     "Rifle, Shotgun & Multigun": N_("Rifle, Shotgun & Multigun")}

DIVISIONS = {sport: [d for _, ds in kinds.values() for d in ds] for sport, kinds in DISCIPLINES.items()}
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


def _plain(text: str) -> str:
    """Only the letters and digits, so "Semi Auto Open Division" and "Semi-Auto Open" are the same."""
    return "".join(c for c in (text or "").casefold().replace("division", "") if c.isalnum())


def _short(sport: str, discipline: str) -> Dict[str, str]:
    """A discipline's divisions by what they are called within it: "open" -> "Shotgun Open"."""
    front, ds = DISCIPLINES[sport][discipline]
    return {_plain(d[len(front):]): d for d in ds}


def discipline_of(sport: str, division: str) -> str:
    """The discipline a division belongs to, or "" when the text doesn't say."""
    t = _plain(division)
    kinds = DISCIPLINES.get(sport, {})
    for name, (_, ds) in kinds.items():
        if t in {_plain(d) for d in ds}:
            return name
    # written by hand, or "Mini Rifle" on its own from before there were two: the longest name it starts with
    for name, (front, _) in sorted(kinds.items(), key=lambda k: -len(k[1][0])):
        if front and t.startswith(_plain(front)):
            return name
    return ""


def same_in(sport: str, discipline: str, division: str) -> str:
    """The division of the same kind in another discipline (Standard -> Shotgun Standard), or ""."""
    was = discipline_of(sport, division)
    t = _plain(division)
    if was and division in DIVISIONS[sport]:
        t = t[len(_plain(DISCIPLINES[sport][was][0])):]
    return _short(sport, discipline).get(t, "")


def from_results(sport: str, division: str, others=(), current: str = "") -> str:
    """A division as a match's results write it, as the app writes it.

    A shotgun match just says "Open". Which discipline that is shows in the other divisions of the match: only one
    with a Modified is a shotgun match. When they fit several, it is the one that is already chosen.
    """
    kinds = DISCIPLINES.get(sport, {})
    name = discipline_of(sport, division)
    if name and kinds[name][0]:
        return next((d for d in DIVISIONS[sport] if _plain(d) == _plain(division)), division)
    seen = {_plain(d) for d in [division, *others] if d}
    fits = [n for n in kinds if seen <= set(_short(sport, n))]
    if not fits or not _plain(division):
        return division
    return _short(sport, current if current in fits else fits[0])[_plain(division)]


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
    return f"+{d}" if d > 0 else (_vt("NONE") if d == 0 else f"{d}")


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
    _m("run_time", N_("RUN TIME"), N_("Live timing"), lambda c: f"{c.st.clock:.3f}", True, unit="s"),
    _m("shots", N_("SHOTS"), N_("Live timing"), lambda c: str(len(c.st.fired)), True),
    _m("shots_of_total", N_("SHOTS"), N_("Live timing"), lambda c: f"{len(c.st.fired)}/{len(c.st.rel)}", True),
    _m("shot_time", N_("SHOT TIME"), N_("Live timing"), lambda c: _t(c.st.last, 3), True, unit="s"),
    _m("split", N_("LAST SPLIT"), N_("Live timing"), lambda c: _t(c.st.split), True, unit="s"),
    _m("draw", N_("DRAW / FIRST SHOT"), N_("Live timing"), lambda c: _t(c.st.fired[0] if c.st.fired else None), True,
       unit="s"),
    _m("fastest_split_live", N_("FASTEST SPLIT"), N_("Live timing"), lambda c: _t(min(_body(c)) if _body(c) else None),
       True, unit="s"),
    _m("avg_split_live", N_("AVG SPLIT"), N_("Live timing"), lambda c: _t(mean(_body(c)) if _body(c) else None), True,
       unit="s"),
    _m("shots_per_sec", N_("SHOTS / SEC"), N_("Live timing"),
       lambda c: f"{len(c.st.fired) / c.st.clock:.2f}" if c.st.clock > 0.2 and c.st.fired else "-", True),
    # stage result – any sport
    _m("official_time", N_("OFFICIAL TIME"), N_("Result"), lambda c: f"{c.track.result_time():.2f}", unit="s"),
    _m("shots_fired", N_("SHOTS FIRED"), N_("Result"), lambda c: str(fired_count(c))),
    _m("min_shots", N_("MINIMUM SHOTS"), N_("Result"),
       lambda c: str(c.min_shots) if getattr(c, "min_shots", 0) else "-"),
    _m("shots_of_min", N_("SHOTS FIRED / REQUIRED"), N_("Result"),
       lambda c: f"{fired_count(c)} / {c.min_shots}" if getattr(c, "min_shots", 0) else str(fired_count(c))),
    _m("makeups", N_("MAKE-UP SHOTS"), N_("Result"), makeup_text),
    _m("first_shot", N_("FIRST SHOT"), N_("Result"), lambda c: _t(c.st.all_splits[0] if c.st.all_splits else None), unit="s"),
    _m("fastest_split", N_("FASTEST SPLIT"), N_("Result"), lambda c: _t(min(_body(c, False)) if _body(c, False) else None),
       unit="s"),
    _m("average_split", N_("AVERAGE SPLIT"), N_("Result"),
       lambda c: _t(mean(_body(c, False)) if _body(c, False) else None), unit="s"),
    _m("longest_split", N_("LONGEST SPLIT"), N_("Result"), lambda c: _t(max(_body(c, False)) if _body(c, False) else None),
       unit="s"),
    # hit factor sports
    _m("hit_factor", N_("HIT FACTOR"), N_("IPSC / USPSA / SRA"), lambda c: f"{c.track.hit_factor():.4f}", sports=HF),
    _m("points", N_("POINTS"), N_("IPSC / USPSA / SRA"), lambda c: f"{c.sh.score:g}", sports=HF),
    _m("max_points", N_("POINTS POSSIBLE"), N_("IPSC / USPSA / SRA"), lambda c: str(5 * c.sh.scored_rounds), sports=HF),
    _m("points_pct", N_("POINTS %"), N_("IPSC / USPSA / SRA"),
       lambda c: f"{100 * c.sh.score / (5 * c.sh.scored_rounds):.1f}%" if c.sh.scored_rounds else "-", sports=HF),
    _m("alpha", N_("ALPHA"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.alpha), sports=HF),
    _m("charlie", N_("CHARLIE"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.charlie), sports=HF),
    _m("delta", N_("DELTA"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.delta), sports=HF),
    _m("mike", N_("MIKE"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.mike), sports=HF),
    _m("steel", N_("STEEL"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.steel), sports=HF),
    _m("no_shoot", N_("NO-SHOOT"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.no_shoot), sports=HF),
    _m("procedurals", N_("PROCEDURALS"), N_("IPSC / USPSA / SRA"), lambda c: str(c.sh.procedurals), sports=HF),
    _m("acdm", "A / C / D / M", N_("IPSC / USPSA / SRA"),
       lambda c: f"{c.sh.alpha}/{c.sh.charlie}/{c.sh.delta}/{c.sh.mike}", sports=HF),
    _m("alpha_pct", N_("ALPHA %"), N_("IPSC / USPSA / SRA"),
       lambda c: f"{100 * c.sh.alpha / c.sh.scored_rounds:.0f}%" if c.sh.scored_rounds else "-", sports=HF),
    _m("hits", N_("HITS"), N_("IPSC / USPSA / SRA"), lambda c: f"{c.sh.hits}/{c.sh.scored_rounds}", sports=HF),
    _m("power_factor", N_("POWER FACTOR"), N_("IPSC / USPSA / SRA"), lambda c: (c.sh.power_factor or "").upper(), sports=HF),
    # DMR (SDSSF)
    _m("dmr_final", N_("STAGE SCORE"), "DMR",
       lambda c: f"{dmr_score(c.track, c.dmr_limit, c.dmr_factor):.2f}", sports={"DMR"}),
    _m("dmr_points", N_("POINTS"), "DMR", lambda c: f"{dmr_hit_points(c.sh):g}", sports={"DMR"}),
    _m("dmr_time_bonus", N_("PAR-TIME POINTS"), "DMR",
       lambda c: f"+{dmr_time_points(c.track, c.dmr_limit, c.dmr_factor):.2f}", sports={"DMR"}),
    _m("dmr_hits", N_("HITS"), "DMR", lambda c: str(c.sh.dmr_hits), sports={"DMR"}),
    _m("dmr_no_shoots", N_("NO-SHOOTS"), "DMR", lambda c: str(c.sh.dmr_no_shoots), sports={"DMR"}),
    _m("dmr_excess", N_("EXCESS ROUNDS"), "DMR", lambda c: str(c.sh.dmr_excess), sports={"DMR"}),
    _m("category", N_("CATEGORY"), N_("Shooter"), lambda c: cat_short(getattr(c.sh, "category", "")) or "-"),
    _m("dmr_deductions", N_("DEDUCTIONS"), "DMR",
       lambda c: f"{float(getattr(c.sh, 'dmr_deductions', 0.0) or 0.0):g}", sports={"DMR"}),
    _m("dmr_limit", N_("PAR TIME"), "DMR",
       lambda c: f"{c.dmr_limit:.0f}" if c.dmr_limit else "-", sports={"DMR"}, unit="s"),
    _m("dmr_left", N_("TIME LEFT"), "DMR",
       lambda c: (f"{max(0.0, c.dmr_limit - c.track.result_time()):.2f}"
                  if c.dmr_limit and c.track.result_time() > 0 else "-"), sports={"DMR"}, unit="s"),
    # IDPA
    _m("idpa_final", N_("FINAL SCORE"), "IDPA", lambda c: f"{final_score(c.track, 'IDPA'):.2f}", sports={"IDPA"},
       unit="s"),
    _m("raw_time", N_("RAW TIME"), "IDPA", lambda c: f"{c.track.result_time():.2f}", sports={"IDPA"}, unit="s"),
    _m("points_down", N_("POINTS DOWN"), "IDPA", lambda c: str(idpa_points_down(c.sh)), sports={"IDPA"}),
    _m("idpa_penalties", N_("PENALTIES"), "IDPA", lambda c: f"+{idpa_penalty_seconds(c.sh):.0f}", sports={"IDPA"},
       unit="s"),
    _m("idpa_zeros", N_("DOWN 0"), "IDPA", lambda c: str(c.sh.idpa_down0), sports={"IDPA"}),
    _m("idpa_ones", N_("DOWN 1"), "IDPA", lambda c: str(c.sh.idpa_down1), sports={"IDPA"}),
    _m("idpa_threes", N_("DOWN 3"), "IDPA", lambda c: str(c.sh.idpa_down3), sports={"IDPA"}),
    _m("idpa_miss", N_("MISSES"), "IDPA", lambda c: str(c.sh.idpa_miss), sports={"IDPA"}),
    _m("pe", N_("PROCEDURAL ERRORS"), "IDPA", lambda c: str(c.sh.idpa_pe), sports={"IDPA"}),
    _m("hnt", N_("HITS NON-THREAT"), "IDPA", lambda c: str(c.sh.idpa_hnt), sports={"IDPA"}),
    _m("ftdr", N_("FTDR"), "IDPA", lambda c: str(c.sh.idpa_ftdr), sports={"IDPA"}),
    # shooter / stage info
    _m("name", N_("SHOOTER"), N_("Info"), lambda c: c.sh.name().upper()),
    _m("full_name", N_("NAME"), N_("Info"), lambda c: f"{c.sh.first_name} {c.sh.last_name}".strip().upper()),
    _m("club", N_("CLUB"), N_("Info"), lambda c: (c.sh.club or "").upper()),
    _m("division", N_("DIVISION"), N_("Info"), lambda c: (c.sh.discipline or "").upper()),
    _m("classification", N_("CLASS"), N_("Info"), lambda c: (c.sh.classification or "-").upper()),
    _m("sport", N_("SPORT"), N_("Info"), lambda c: c.sport),
    _m("stage", N_("STAGE"), N_("Info"), lambda c: (c.stage or "").upper()),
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
        applog.quiet("a figure couldn't be worked out")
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


ZONES = {"alpha", "charlie", "delta", "acdm", "alpha_pct"}


def suits(key: str, sport: str, target: str = "auto") -> bool:
    """Whether a figure says anything for this sport and the target chosen for the end screen."""
    m = METRICS.get(key)
    if m is None or m.sports is not None and sport not in m.sports:
        return False
    return not (target == "steel" and key in ZONES)         # steel is hit or it isn't
