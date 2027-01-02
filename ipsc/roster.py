"""Saved shooters, so name, club, division, class, logos and sponsors needn't be retyped per stage.

Stored in the user data folder as shooters.json (logo images included, so the list works for any
project). Per-stage results – hits, points, penalties, DQ – are never saved here.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from . import applog, overlays, scoring
from .i18n import tr as _tr
from .folders import data_dir
from .models import Shooter
from .theme import Asset

FILE_NAME = "shooters.json"


@dataclass
class Profile:
    first_name: str = ""
    last_name: str = ""
    display_name: str = ""
    club: str = ""
    divisions: Dict[str, str] = field(default_factory=dict)        # sport -> division
    by_discipline: Dict[str, str] = field(default_factory=dict)    # discipline_key -> division
    classifications: Dict[str, str] = field(default_factory=dict)  # sport -> class
    power_factor: str = "Minor"
    logo_id: str = ""
    club_logo_id: str = ""
    sponsor_ids: List[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.first_name.strip()} {self.last_name.strip()}".strip().casefold()

    @property
    def label(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip() or self.display_name or _tr("(no name)")
        return f"{name} – {self.club}" if self.club else name

    def asset_ids(self) -> List[str]:
        return [i for i in [self.logo_id, self.club_logo_id, *self.sponsor_ids] if i]


def discipline_key(sport: str, discipline: str) -> str:
    """What a division is saved under. IPSC's go without the sport, since they came first."""
    return discipline if sport == "IPSC" else f"{sport}/{discipline}"


def profile_from_shooter(sh: Shooter, sport: str) -> Profile:
    kind = scoring.discipline_of(sport, sh.discipline)
    return Profile(by_discipline={discipline_key(sport, kind): sh.discipline} if kind else {},
                   first_name=sh.first_name, last_name=sh.last_name,
                   display_name=sh.display_name if sh.display_name != sh.auto_display_name() else "",
                   club=sh.club, divisions={sport: sh.discipline}, classifications={sport: sh.classification},
                   power_factor=sh.power_factor, logo_id=sh.logo_id, club_logo_id=sh.club_logo_id,
                   sponsor_ids=list(sh.sponsor_ids))


class Roster:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_dir() / FILE_NAME
        self.profiles: List[Profile] = []
        self.assets: Dict[str, Asset] = {}
        self.last: List[str] = []                     # keys of the shooters used on the last stage
        self.last_setup: Dict[str, str] = {}          # mode / sport / layout of the last stage
        self.load()

    # -- storage -------------------------------------------------------------------
    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            applog.quiet("the saved shooters couldn't be read", major=True)
            return
        known = set(Profile.__dataclass_fields__)
        self.profiles = [Profile(**{k: v for k, v in p.items() if k in known}) for p in d.get("shooters", [])]
        self.assets = {k: Asset(name=a.get("name", ""), data=a.get("data", ""), id=k)
                       for k, a in d.get("assets", {}).items()}
        self.last = list(d.get("last", []))
        self.last_setup = dict(d.get("last_setup", {}))

    def save(self):
        used = {i for p in self.profiles for i in p.asset_ids()}
        self.assets = {k: a for k, a in self.assets.items() if k in used}   # drop orphaned images
        d = {"version": 1, "shooters": [asdict(p) for p in self.sorted()],
             "assets": {k: {"name": a.name, "data": a.data} for k, a in self.assets.items()},
             "last": self.last, "last_setup": self.last_setup}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)                     # never leaves a half-written file

    # -- profiles --------------------------------------------------------------------
    def sorted(self) -> List[Profile]:
        return sorted(self.profiles, key=lambda p: (p.last_name.casefold(), p.first_name.casefold()))

    def find(self, key: str) -> Optional[Profile]:
        return next((p for p in self.profiles if p.key == key), None)

    def upsert(self, prof: Profile, project_assets: Dict[str, Asset]) -> Optional[Profile]:
        """Add or update the profile with the same name. Keeps divisions/classes for other sports."""
        if not prof.key:
            return None
        overlays.folder(prof.first_name, prof.last_name, make=True)          # for overlays of their own
        for i in prof.asset_ids():
            if i in project_assets:
                self.assets[i] = project_assets[i]
        old = self.find(prof.key)
        if old is None:
            self.profiles.append(prof)
            return prof
        old.first_name, old.last_name = prof.first_name, prof.last_name
        old.display_name, old.club, old.power_factor = prof.display_name, prof.club, prof.power_factor
        old.divisions.update({k: v for k, v in prof.divisions.items() if v})
        old.by_discipline.update(prof.by_discipline)
        old.classifications.update(prof.classifications)
        old.logo_id, old.club_logo_id, old.sponsor_ids = prof.logo_id, prof.club_logo_id, prof.sponsor_ids
        return old

    def remove(self, key: str):
        self.profiles = [p for p in self.profiles if p.key != key]
        self.last = [k for k in self.last if k != key]

    def apply_to(self, prof: Profile, sh: Shooter, sport: str, project_assets: Dict[str, Asset]):
        """Fill a stage's shooter from a profile (copying its logos into the project). Hits untouched."""
        sh.first_name, sh.last_name, sh.club = prof.first_name, prof.last_name, prof.club
        sh.display_name = prof.display_name or Shooter(first_name=prof.first_name,
                                                       last_name=prof.last_name).auto_display_name()
        if sport in prof.divisions:
            sh.discipline = prof.divisions[sport]
        sh.classification = prof.classifications.get(sport, "")
        sh.power_factor = prof.power_factor or "Minor"
        for i in prof.asset_ids():
            if i in self.assets and i not in project_assets:
                project_assets[i] = self.assets[i]
        sh.logo_id, sh.club_logo_id, sh.sponsor_ids = prof.logo_id, prof.club_logo_id, list(prof.sponsor_ids)
