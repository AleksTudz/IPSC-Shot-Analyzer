"""Data model for a stage analysis project (one or two shooters)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple

from .i18n import tr as _tr
from .theme import Asset, Theme, default_theme

MODE_HUD = "hud"
MODE_TOPDOWN = "topdown"
MODE_SBS = "sbs"
MODES = {
    MODE_HUD: _tr("HUD (head/body cam)"),
    MODE_TOPDOWN: _tr("Top-down (single shooter, with movement trace)"),
    MODE_SBS: _tr("Side-by-side (two shooters, top-down)"),
}

LAYOUT_PANELS = "panels"
LAYOUT_GHOST = "ghost"

DISCIPLINES = [
    # Handgun
    "Open", "Standard", "Optics", "Production", "Production Optics", "Classic", "Revolver",
    # PCC
    "PCC Optics", "PCC Iron",
    # Rifle / shotgun / rimfire
    "Mini Rifle", "Rifle Semi-Auto Open", "Rifle Semi-Auto Standard", "Shotgun Standard", "Shotgun Open",
]

SHOOTER_COLORS = ["#D6B25E", "#6F8FB8"]


@dataclass
class Shooter:
    first_name: str = ""
    last_name: str = ""
    display_name: str = ""          # e.g. "J. Andersson" – auto-filled, editable
    club: str = ""
    discipline: str = "Production"
    category: str = ""              # Lady / Junior / Senior / Super Senior - who they are entered as
    score: float = 0.0              # final stage points
    alpha: int = 0
    charlie: int = 0
    delta: int = 0
    mike: int = 0
    no_shoot: int = 0
    dq: bool = False
    stage_win: bool = False       # marked by hand: this shooter won the stage
    procedurals: int = 0
    steel: int = 0                  # how many of the alphas were on steel, where there is no charlie or delta
    power_factor: str = "Minor"     # IPSC / USPSA: Major or Minor
    classification: str = ""
    # IDPA
    # DMR (SDSSF): one point a hit, minus a point per no-shoot impact and per round over the limit,
    # plus a time factor only when every target was hit inside the time limit
    dmr_hits: int = 0
    dmr_no_shoots: int = 0
    dmr_excess: int = 0
    dmr_all_hit: bool = True
    dmr_deductions: float = 0.0   # the Deductions column in DMR results, subtracted from the points

    idpa_down0: int = 0
    idpa_down1: int = 0
    idpa_down3: int = 0
    idpa_miss: int = 0
    idpa_pe: int = 0
    idpa_hnt: int = 0
    idpa_ftdr: int = 0
    # Where they came on this stage, when the results have been fetched. 0 means not known,
    # which is the usual case - these are only filled in from Shoot'n Score It.
    stage_place: int = 0            # placing on this stage, in their own division
    stage_place_of: int = 0         # out of how many in that division
    combined_place: int = 0         # placing on this stage, combined across divisions
    combined_place_of: int = 0
    stage_field: List[float] = field(default_factory=list)   # the others' hit factors in their division
    stage_best_hf: float = 0.0      # the winning hit factor in their division, for the gauge's scale
    official_time: float = 0.0      # time on the RO's shot timer (0 = not entered)
    rounds_fired: int = 0           # shots actually fired on the stage (0 = not entered)
    gun_hits: Dict[str, Dict[str, int]] = field(default_factory=dict)   # A, C, D and M for each weapon, see guns.py
    # images (asset ids)
    logo_id: str = ""               # personal / team logo
    club_logo_id: str = ""
    sponsor_ids: List[str] = field(default_factory=list)

    def auto_display_name(self) -> str:
        first = self.first_name.strip()
        last = self.last_name.strip()
        if first and last:
            return f"{first[0].upper()}. {last}"
        return first or last

    def name(self) -> str:
        return self.display_name.strip() or self.auto_display_name() or _tr("Shooter")

    @property
    def hits(self) -> int:
        return self.alpha + self.charlie + self.delta

    @property
    def scored_rounds(self) -> int:
        return self.alpha + self.charlie + self.delta + self.mike


@dataclass
class Track:
    """One video + one shooter + the timing derived from it."""
    video_path: str = ""
    shooter: Shooter = field(default_factory=Shooter)
    beep_time: Optional[float] = None       # seconds into the source video
    shots: List[float] = field(default_factory=list)       # seconds into the source video
    shot_conf: List[float] = field(default_factory=list)   # 0..1 visual confirmation per shot (-1 = n/a)
    stop_time: Optional[float] = None       # manual "last shot is here" cut-off (source seconds)
    trace: List[Tuple[float, float, float]] = field(default_factory=list)  # (t, x_norm, y_norm)
    trace_by: str = ""                    # "follow": gaps in the trace mean the shooter was lost there
    # The trace as it was followed, before it was tidied into stops and legs, so that switching
    # between the two never needs the video looked at again. Empty for traces from before.
    trace_full: List[Tuple[float, float, float]] = field(default_factory=list)
    trace_major: bool = True              # show stops and the legs between, not every sway
    trace_stops: List[Tuple[float, float, float, float]] = field(default_factory=list)  # (from, to, x, y)
    trace_size: float = 0.0               # shooter's typical size in the video, in frame heights
    # Where the shooter may be: the ground inside the fault lines, traced on the picture as
    # one region or several, since a stage can have more than one place a competitor may
    # stand. A competitor is always inside them, so the trace never has to consider anything
    # outside - which rules out most of the frame, the berms and the spoil heaps included,
    # before any matching is attempted. Read it through faultlines.regions_of(), which also
    # accepts the single bare polygon that stages saved earlier today may hold.
    shoot_area: List = field(default_factory=list)
    # The line or lines the shooter actually walks, inside that area: a thin corridor rather
    # than a region, and a much tighter constraint where it is drawn. Stored as polylines of
    # normalised points; the tracker gives them a width.
    shoot_path: List = field(default_factory=list)
    def show_trace(self, major: Optional[bool] = None, aspect: float = 16 / 9) -> None:
        """Make the drawn trace from the followed one: tidied, or exactly as it was followed."""
        from . import autofind
        if major is not None:
            self.trace_major = major
        if not self.trace_full:
            return
        if self.trace_major:
            self.trace, self.trace_stops = autofind.major(self.trace_full, self.trace_size, aspect)
        else:
            self.trace, self.trace_stops = list(self.trace_full), []

    def clear_trace(self) -> None:
        self.trace, self.trace_full, self.trace_stops, self.trace_by = [], [], [], ""

    # Going through the run afterwards (review.py): what each shot was, as [time, kind], and how the
    # run divides into positions.
    shot_marks: List[list] = field(default_factory=list)
    # What kind of target each shot was at, where the user has said so: [[t, "paper", "popper" or "plate"], ...]
    target_kinds: List[list] = field(default_factory=list)
    place_by_hand: bool = False          # the user has divided it; otherwise it is worked out
    place_starts: List[float] = field(default_factory=list)   # the first shot of each position
    place_needs: List[int] = field(default_factory=list)      # shots each position takes, 0 = not said
    # What the time before a shot was, as [the shot, "S" split, "T" transition, "R" reload or "J" malfunction],
    # or "-" where the user said there was no reload. And how many rounds the gun holds from the start, 0 = not said.
    pauses: List[list] = field(default_factory=list)
    rounds_in_gun: int = 0
    guns: List[list] = field(default_factory=list)            # [first shot, silhouette, own name], see guns.py
    # Head camera: when the gun left one target and came to rest on the next (aim.py), as [shot before, shot after,
    # left, arrived, how far, why it couldn't be measured, 1 = put right by hand]. And where the user pointed out the
    # gun, as [the shot, x, y] in picture widths.
    aim: List[list] = field(default_factory=list)
    gun_spot: List[float] = field(default_factory=list)
    # Which target each shot was aimed at, and when the aim came onto it (aimed.py), and where the gun points, from
    # where it is seen.
    aimed: List[dict] = field(default_factory=list)
    aim_off: List[float] = field(default_factory=list)
    log_id: str = ""                     # this run in the training log (journal.py)
    what_ifs: List[dict] = field(default_factory=list)        # saved what-if runs
    rejected: List[float] = field(default_factory=list)   # loud bangs ignored: no gun recoil (HUD)
    gun_roi: Optional[Tuple[float, float, float, float]] = None   # where the gun is in a HUD frame
    camera: str = ""                      # "hud" or "topdown"; "" = follow the stage's own type
    rejected_by: str = ""                 # "recoil" or "ai"
    rejected_why: List[str] = field(default_factory=list)   # per rejected bang: "quiet" / "recoil" / "ai"
    hand_edited: bool = False             # shots / beep corrected by hand -> the AI learns from this stage
    learn_id: str = ""                    # this stage's entry in the AI's memory (replaced as you correct)

    # --- derived ---------------------------------------------------------
    def sorted_shots(self) -> List[float]:
        shots = sorted(self.shots)
        if self.beep_time is not None:
            shots = [s for s in shots if s > self.beep_time]
        if self.stop_time is not None:
            shots = [s for s in shots if s <= self.stop_time + 1e-6]
        return shots

    def rel_shots(self) -> List[float]:
        if self.beep_time is None:
            return []
        return [s - self.beep_time for s in self.sorted_shots()]

    def final_time(self) -> float:
        """End of the run after the start: the last shot; without shots (e.g. silent top-down video)
        the shot timer's time, or the cut-off you set."""
        rel = self.rel_shots()
        if rel:
            return rel[-1]
        if self.shooter.official_time > 0:
            return self.shooter.official_time
        if self.stop_time is not None and self.beep_time is not None:
            return max(0.0, self.stop_time - self.beep_time)
        return 0.0

    def result_time(self) -> float:
        """The stage time for scoring: the shot timer's time if entered, else measured from video."""
        return self.shooter.official_time if self.shooter.official_time > 0 else self.final_time()

    def hit_factor(self) -> float:
        t = self.result_time()
        if t <= 0 or self.shooter.dq:
            return 0.0
        return max(self.shooter.score, 0.0) / t

    def set_shots(self, shots: List[float], conf: Optional[List[float]] = None):
        pairs = sorted(zip(shots, conf if conf is not None else [-1.0] * len(shots)))
        self.shots = [p[0] for p in pairs]
        self.shot_conf = [p[1] for p in pairs]

    def conf_for(self, shot_time: float) -> float:
        for s, c in zip(self.shots, self.shot_conf):
            if abs(s - shot_time) < 1e-9:
                return c
        return -1.0


@dataclass
class ExportSettings:
    preroll: float = 2.0          # seconds of video before the beep
    postroll: float = 1.5         # seconds after the last shot
    end_screen: float = 6.0       # seconds the result card is shown
    pulse_ms: int = 250           # how long the "last shot" pulse lasts
    max_height: int = 1080        # output height; 0 = keep the source resolution
    ghost_opacity: float = 0.75   # how strongly shooter 2 is laid over
    ghost_v: int = 2              # 1 (absent): from when the whole second bay was, at 0.30 as standard
    crf: int = 18                 # constant-quality setting (lower = better, bigger)
    size_mode: str = "quality"    # "quality" (crf) or "size" (aim at target_mb)
    target_mb: float = 24.0       # wanted file size when size_mode == "size"
    max_fps: int = 0
    aspect: str = ""              # "" = as composed; "9:16" = vertical output for Instagram
    fps: int = 0                  # 0 = as fast as the footage allows; otherwise an exact rate              # cap the output frame rate; 0 = keep the source rate
    preset: str = "youtube"       # which output preset these settings came from
    # trim: where the exported clip starts and where the action ends, in seconds from the beep.
    # None = work it out from preroll / postroll as before.
    trim_in: Optional[float] = None
    trim_out: Optional[float] = None
    # how the result screen arrives, sits and leaves
    end_in: str = "fade"          # effect name from overlay.EFFECTS
    end_in_ms: int = 600
    end_hold: float = 4.5         # seconds fully visible, after it has arrived
    end_out: str = "none"
    end_out_ms: int = 600
    end_show: bool = True         # False: the clip ends with the run
    end_animate: bool = True      # False: the result screen simply appears, with no effects or holes
    holes: bool = True            # punch the hits into the target one by one
    holes_ms: int = 1600          # how long all the holes take to land
    # start-of-clip animations
    intro_marker: str = "lock"    # over the tracked shooter (top-down / side-by-side)
    intro_hud: str = "slide"      # how the elements along the top of a HUD clip arrive
    intro_ms: int = 1500
    splits_anim: bool = True      # animate each new split as it joins the list

    def end_total(self) -> float:
        """Whole result screen: arriving + visible + leaving."""
        return self.end_in_ms / 1000.0 + max(0.0, self.end_hold) + self.end_out_ms / 1000.0


def export_settings(d: dict) -> "ExportSettings":
    """From a saved file. The old standard ghost was meant for a whole bay, and hides one person."""
    d = dict(d)
    if "ghost_v" not in d and abs(float(d.get("ghost_opacity", 0.30)) - 0.30) < 0.005:
        d.pop("ghost_opacity", None)
    return ExportSettings(**d)


CAMERA_HUD, CAMERA_TOPDOWN = "hud", "topdown"
CAMERAS = [(CAMERA_HUD, _tr("Head-cam / chest-cam (HUD)")), (CAMERA_TOPDOWN, _tr("Drone / fixed camera (top-down)"))]


def camera_of(project, track) -> str:
    """What kind of footage this shooter's video is.

    Side-by-side can mix the two - a head-cam against a drone clip - so each shooter carries their
    own answer. Left unset it follows the stage type, which is what older projects do.
    """
    if getattr(track, "camera", "") in (CAMERA_HUD, CAMERA_TOPDOWN):
        return track.camera
    return CAMERA_HUD if project.mode == MODE_HUD else CAMERA_TOPDOWN


@dataclass
class Project:
    mode: str = MODE_HUD
    sport: str = "IPSC"
    layout: str = LAYOUT_PANELS   # side-by-side only
    match_name: str = ""          # the match this stage belongs to, for the overlay
    stage_no: str = ""            # the stage's number as printed, so "3", "3A" and "12" all work
    stage_name: str = ""
    min_shots: int = 0            # rounds the stage requires as a minimum (0 = not entered)
    dmr_time_limit: float = 0.0    # DMR: the stage's par time in seconds (0 = none set)
    dmr_time_factor: float = 0.05  # DMR: par-time points per second remaining, 0.01-2.0
    cross_trace: bool = True      # side-by-side panels: also draw the other shooter's path (70 % translucent)
    tracks: List[Track] = field(default_factory=lambda: [Track()])
    export: ExportSettings = field(default_factory=ExportSettings)
    theme: Theme = field(default_factory=default_theme)
    assets: Dict[str, Asset] = field(default_factory=dict)
    overlays: Dict[str, Theme] = field(default_factory=dict)      # export preset -> an overlay of its own
    overlay_file: str = ""        # the file in the shooter's folder that `theme` came from, if it did
    history: str = ""             # undo steps since the last deliberate save (see ipsc/history.py)

    # --- persistence -----------------------------------------------------
    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1)

    @staticmethod
    def from_json(text: str) -> "Project":
        d = json.loads(text)
        tracks = []
        for td in d.get("tracks", []):
            sh = Shooter(**td.pop("shooter", {}))
            for key in ("trace", "trace_full", "trace_stops"):
                td[key] = [tuple(x) for x in td.get(key, [])]
            for key in ("shoot_area", "shoot_path"):
                td[key] = [[tuple(p) for p in r] if isinstance(r[0], (list, tuple)) else tuple(r)
                           for r in td.get(key, []) if r]
            tracks.append(Track(shooter=sh, **td))
        assets = {}
        for k, a in d.get("assets", {}).items():
            assets[k] = Asset(**a)
        return Project(
            history=d.get("history", "") or "",
            sport=d.get("sport", "IPSC"),
            theme=Theme.from_dict(d.get("theme")),
            assets=assets,
            overlays={k: Theme.from_dict(t) for k, t in (d.get("overlays") or {}).items()},
            overlay_file=d.get("overlay_file", "") or "",
            mode=d.get("mode", MODE_HUD),
            layout=d.get("layout", LAYOUT_PANELS),
            match_name=d.get("match_name", "") or "",
            stage_no=str(d.get("stage_no", "") or ""),
            stage_name=d.get("stage_name", ""),
            min_shots=int(d.get("min_shots", 0) or 0),
            dmr_time_limit=float(d.get("dmr_time_limit", 0.0) or 0.0),
            dmr_time_factor=float(d.get("dmr_time_factor", 0.05) or 0.05),
            cross_trace=d.get("cross_trace", True),
            tracks=tracks or [Track()],
            export=export_settings(d.get("export", {})),
        )
