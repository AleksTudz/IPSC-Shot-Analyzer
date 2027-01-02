"""App-wide settings (File ▸ Settings…), kept in settings.json in the app's data folder.

Everything that isn't about the video being analysed lives here: detection defaults, the AI shot
model, sound, export defaults, the default overlay, and a few general options. Per-stage things
(beep, shots, gun area, trace, shooter results) stay in the project file.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from typing import Optional

from . import applog
from .folders import data_dir

FILE_NAME = "settings.json"


@dataclass
class AppSettings:
    # language: "" = the computer's; the video's stays English until it is chosen, "app" = as the app
    language: str = ""
    video_language: str = "en"
    # detection
    sensitivity: int = 50                # 0..100
    min_split_ms: int = 100              # shortest split
    require_visual: bool = False         # top-down / side-by-side: bang must show movement or flash
    look_for_steel: bool = True          # when the aim is measured
    recoil_check: bool = False           # HUD: only bangs where the gun recoils (experimental)
    recoil_strictness: int = 50          # 0..100
    ask_timer: bool = True               # ask for the shot timer result when analysing
    # AI shot model
    use_ai: bool = True
    auto_teach: bool = True              # learn from each exported stage
    log_stages: bool = True              # saved and exported stages go in the training log
    learn_while_editing: bool = True     # learn in the background whenever you correct shots by hand
    # sound
    sound_device: str = ""               # "" = the system's default output
    volume: int = 100                    # 0..100
    hq_playback: bool = False            # True: full-quality copy at the sound card's rate; False: standard
    # video
    preview_max_w: int = 1280            # preview decoding width cap (lower = smoother on slow PCs)
    hwaccel: bool = True                 # use the graphics card to decode video
    gpu_export: bool = False             # let an Nvidia card encode exported stages
    verbose_log: bool = False            # Help ▸ Verbose logging: a running commentary for bug reports
    own_guns: list = field(default_factory=list)      # the user's own weapons: [silhouette, name]
    # new stages
    autosave: bool = True            # keep the open stage written to disk without being asked
    autosave_secs: int = 45          # how often, at most, while it keeps changing
    start_like_last: bool = True         # new stage starts with the last stage's shooters / type / sport
    default_theme: str = ""              # saved overlay theme file for new stages ("" = built-in look)
    # export defaults for new stages
    preroll: float = 2.0
    postroll: float = 1.5
    end_screen: float = 6.0
    max_height: int = 1080               # 0 = keep the source resolution
    crf: int = 18
    ghost_opacity: float = 0.75
    ghost_v: int = 2                     # 2: only the shooter is laid over, so it can be strong
    size_mode: str = "quality"           # "quality" or "size"
    target_mb: float = 24.0
    max_fps: int = 0                     # 0 = keep the source frame rate
    export_preset: str = "youtube"       # which output preset new stages start from
    # how the result screen arrives, sits and leaves
    end_in: str = "fade"
    end_in_ms: int = 600
    end_hold: float = 4.5
    end_out: str = "none"
    end_out_ms: int = 600
    end_animate: bool = True             # off: the result screen just appears
    holes: bool = True                   # punch the hits into the target one by one
    holes_ms: int = 1600
    intro_marker: str = "lock"           # start-of-clip animation over the tracked shooter
    intro_hud: str = "slide"             # …and for the overlay along the top
    intro_ms: int = 1500
    splits_anim: bool = True

    # ------------------------------------------------------------------------------------
    @classmethod
    def load(cls, path=None) -> "AppSettings":
        path = path or data_dir() / FILE_NAME
        try:
            d = json.loads(open(path, encoding="utf-8").read())
        except (OSError, ValueError):
            applog.quiet("the settings couldn't be read, so the defaults are used", major=True)
            return cls()
        known = {f.name: f.type for f in fields(cls)}
        s = cls()
        if "ghost_v" not in d and abs(float(d.get("ghost_opacity") or 0) - 0.30) < 0.005:
            d = {k: v for k, v in d.items() if k != "ghost_opacity"}      # the old standard, not a choice
        for k, v in d.items():
            if k in known:
                try:
                    setattr(s, k, type(getattr(s, k))(v))
                except (TypeError, ValueError):
                    applog.quiet("a setting had a value that can't be used")
        return s

    def save(self, path=None):
        path = path or data_dir() / FILE_NAME
        tmp = str(path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, indent=1)
        os.replace(tmp, path)

    def apply_export_defaults(self, export) -> None:
        """Fill a new project's export settings from these defaults."""
        for k in ("preroll", "postroll", "end_screen", "max_height", "crf", "ghost_opacity",
                  "size_mode", "target_mb", "max_fps", "end_in", "end_in_ms", "end_hold",
                  "end_out", "end_out_ms", "holes", "holes_ms", "end_animate",
                  "intro_marker", "intro_hud", "intro_ms", "splits_anim"):
            if hasattr(export, k):
                setattr(export, k, getattr(self, k))
        if hasattr(export, "preset"):
            export.preset = self.export_preset


_current: Optional[AppSettings] = None


def get() -> AppSettings:
    global _current
    if _current is None:
        _current = AppSettings.load()
    return _current


def set_current(s: AppSettings):
    global _current
    _current = s
