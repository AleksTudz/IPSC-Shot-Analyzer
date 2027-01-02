"""A match: several stages in order, plus whatever else belongs in the film.

A match does not absorb stages - it points at them. Each entry names a stage file that the ordinary
editor opens, analyses and saves exactly as it does today, so:

* stages made before matches existed drop straight into one;
* editing a stage updates every match that uses it, with nothing to re-add;
* a match file stays small enough to read.

The cost of referencing is that a file can move out from under the match, so an entry knows how to
report itself as missing rather than quietly disappearing, and paths are stored relative to the match
file wherever possible so moving the whole folder keeps them.

Entries are not all stages. A clip entry is a plain video - an outro, bloopers, a drone pass - that
is never analysed and carries only a label the user writes themselves.

Nothing here imports Qt. The undo history in ipsc/history.py and the autosaving in ipsc/autosave.py
both work on plain JSON state, so a match gets both without either knowing a match exists.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, replace
from typing import Dict, List, Optional

from . import applog
from .i18n import tr as _tr, vt
from .autosave import atomic_write
from .models import ExportSettings, export_settings
from . import transitions
from .transitions import Join

TEXT_POS = ("top", "center", "bottom")
TEXT_ALIGN = ("left", "center", "right")

KIND_STAGE = "stage"      # a .ipsc.json the editor can open
KIND_CLIP = "clip"        # a video file, passed through untouched

SUFFIX = ".ipscmatch.json"
LAST = 999                # Entry.after for a clip that comes when all the stages have been shown


def _rel(path: str, base_dir: str) -> str:
    """Relative to the match file when that makes sense, so moving the folder keeps the link."""
    if not path or not base_dir:
        return path
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(base_dir))
    except ValueError:                      # different drive on Windows
        return path
    return rel if not rel.startswith(".." + os.sep + ".." + os.sep) else os.path.abspath(path)


@dataclass
class Entry:
    kind: str = KIND_STAGE
    path: str = ""
    label: str = ""           # free text, the user's own words: "Bloopers", "Prize table"
    title: str = ""           # what to show in the list; filled in when added
    number: str = ""          # the stage's number on the match's schedule, shown in the list
    include: bool = True      # part of the next export
    caption: bool = False     # draw the label on screen during this entry
    trim_in: float = 0.0      # seconds to drop from the start (clips only; a stage trims its own)
    trim_out: float = 0.0     # where to stop, in seconds from the clip's start; 0 = run to the end
    gain: float = 1.0         # this entry's own sound: 1 as recorded, 0 silent, above 1 louder
    join: Join = field(default_factory=Join)            # how it takes over from what comes before
    card: "Intro" = field(default_factory=lambda: stage_card())        # introduces it, when switched on
    card_join: Join = field(default_factory=lambda: Join(kind="fade", ms=500))      # from the card into it
    result: str = ""          # the result screen: "" as the stage has it, or "none"
    after: int = -1           # a clip from a match preset: how many stages it comes after. -1 for any other

    def span(self) -> tuple:
        """(start, length) for ffmpeg, or (start, None) when it runs to the end."""
        a = max(0.0, float(self.trim_in or 0.0))
        b = float(self.trim_out or 0.0)
        return (a, (b - a) if b > a else None)

    def abs_path(self, base_dir: str) -> str:
        if not self.path:
            return ""
        return self.path if os.path.isabs(self.path) else os.path.normpath(os.path.join(base_dir, self.path))

    def exists(self, base_dir: str) -> bool:
        p = self.abs_path(base_dir)
        return bool(p) and os.path.exists(p)

    def display(self, base_dir: str = "") -> str:
        name = self.title or self.label or os.path.basename(self.path) or "(empty)"
        if self.kind == KIND_CLIP and self.label and self.label != name:
            name = f"{self.label} – {name}"
        # Stages are added in the order they were shot, which is rarely the order they are
        # listed in, and the name alone does not say which stage is which.
        if self.kind == KIND_STAGE and self.number and not name.startswith(self.number):
            name = f"{self.number}. {name}"
        return name if (not base_dir or self.exists(base_dir)) else _tr("{0}  [missing]", name)


@dataclass
class Intro:
    """The title card the match opens with."""
    enabled: bool = False
    image: str = ""           # a picture to fill the frame behind the text
    title: str = ""
    subtitle: str = ""
    seconds: float = 4.0
    effect_in: str = "fade"
    effect_out: str = "fade"
    in_ms: int = 600
    out_ms: int = 600
    hud_effect: str = "slide"  # how the text itself arrives; see ipsc/intro.py
    text_pos: str = "center"   # kept so older match files still open; sets title_y on load
    text_align: str = "center"  # left / center / right - how each line is anchored to its x
    # exact placement, as a fraction of the frame
    title_x: float = 0.5
    title_y: float = 0.40
    sub_x: float = 0.5
    sub_y: float = 0.53
    title_size: float = 1.0    # multiplier on the default size
    sub_size: float = 1.0
    font: str = ""             # "" = the overlay theme's own font
    text_anim: str = "fade"    # see ipsc/intro_card.TEXT_ANIMS
    anim_ms: int = 700         # how long the words take to arrive, and to leave
    # the picture behind them
    image_fit: str = "cover"   # cover / contain / stretch / manual
    image_scale: float = 1.0
    # Which part of the picture to keep when it is bigger than the frame, as a fraction of
    # the overflow: 0.5 is the middle, 0 the left or top edge, 1 the right or bottom. Only
    # does anything when there is overflow to choose from - that is, not for "contain".
    image_x: float = 0.5
    image_y: float = 0.5
    image_anim: str = "none"   # see ipsc/intro_card.IMAGE_ANIMS
    image_dim: float = 0.45
    # Sponsors and the like: a row of logos along the card, laid out for you rather than
    # placed one by one. Kept separate from `image`, which is the picture behind everything.
    image_from: str = ""       # "first": the first picture of what it introduces, blurred, instead of `image`
    logos: List[str] = field(default_factory=list)
    logo_h: float = 0.11       # each logo's height, as a fraction of the card
    logo_y: float = 0.86       # where the row sits, as a fraction of the card
    logo_gap: float = 0.025    # space between them, as a fraction of the width
    logo_band: bool = True     # a dark strip behind the row, so pale logos still read
    logo_anim: str = "fade"    # see ipsc/intro_card.TEXT_ANIMS    # how far the picture is darkened so the words read


def stage_card() -> Intro:
    """What introduces a stage, until it is changed: its number, its name, over its own first picture."""
    return Intro(title="{stage}", subtitle="{name}", seconds=2.5, in_ms=400, out_ms=400, text_anim="slide_up", anim_ms=450,
                 image_from="first", image_dim=0.55)


@dataclass
class Audio:
    """Everything the film sounds like: the clips, the music under them, and the output level."""
    path: str = ""
    gain: float = 0.35        # the music, relative to the clips' own sound
    duck: bool = True         # drop the music while a clip has sound of its own
    fade_in: float = 1.0
    fade_out: float = 2.0
    clips: float = 1.0        # every clip's own sound, on top of its individual level
    master: float = 1.0       # the finished film's output level
    start: float = 0.0        # where in the film the music begins
    trim_in: float = 0.0      # how much of the music's head to cut
    trim_out: float = 0.0     # how much of its tail to cut
    loop: bool = True         # repeat the kept part to fill the film

    def length(self, full: float = 0.0) -> float:
        """How long the kept part of the music runs, or 0.0 when there is none.

        ``full`` is the track's own length; passing 0.0 means it is not known yet, in
        which case only the trims are known and the caller gets what they imply.
        """
        if not self.path:
            return 0.0
        if full <= 0.0:
            return 0.0
        return max(0.0, full - max(0.0, self.trim_in) - max(0.0, self.trim_out))


@dataclass
class Match:
    name: str = ""
    date: str = ""
    club: str = ""
    entries: List[Entry] = field(default_factory=list)
    intro: Intro = field(default_factory=Intro)
    audio: Audio = field(default_factory=Audio)
    export: ExportSettings = field(default_factory=ExportSettings)
    closing: Join = field(default_factory=Join)      # how the film ends
    styles: List[dict] = field(default_factory=list)  # from a match preset: how each new stage is introduced
    history: str = ""         # undo steps since the last deliberate save
    base_dir: str = ""        # where the match file lives; not saved, set on load

    # --- the list ---------------------------------------------------------
    def add_stage(self, path: str, title: str = "") -> Entry:
        e = Entry(kind=KIND_STAGE, path=_rel(path, self.base_dir), title=title or _stage_title(path),
                  number=_stage_number(path))
        n = sum(q.kind == KIND_STAGE for q in self.entries)
        self.dress(e, n)
        self.entries.insert(self.place_for(n, stage=True), e)
        return e

    def place_for(self, n: int, stage: bool = False) -> int:
        """Where something that comes after `n` stages goes. A new stage goes in before the preset's outro."""
        seen = at = 0
        for i, q in enumerate(self.entries):
            if q.kind == KIND_STAGE:
                seen += 1
                if seen > n:
                    return i
                at = i + 1
            elif q.after < 0 or (q.after <= n if not stage else q.after <= seen):
                at = i + 1
        return at

    def dress(self, entry: Entry, n: int) -> None:
        """Give a stage the transition and the card that the preset has for the n:th one. With more stages than the preset
        had, the rest get what most of them have."""
        if not self.styles:
            return
        said = [json.dumps(q, sort_keys=True) for q in self.styles[1:] or self.styles]
        d = self.styles[n] if n < len(self.styles) else json.loads(max(said, key=said.count))
        entry.join, entry.card_join = transitions.from_dict(d.get("join")), transitions.from_dict(d.get("card_join"))
        entry.card = Intro(**{k: v for k, v in (d.get("card") or {}).items() if k in Intro.__annotations__})
        entry.result = "none" if d.get("result") == "none" else ""

    def add_clip(self, path: str, label: str = "") -> Entry:
        e = Entry(kind=KIND_CLIP, path=_rel(path, self.base_dir), label=label,
                  title=os.path.splitext(os.path.basename(path))[0])
        self.entries.append(e)
        return e

    def move(self, i: int, j: int) -> None:
        """Put entry i at position j. Out-of-range moves are ignored rather than raising."""
        if not (0 <= i < len(self.entries)):
            return
        j = max(0, min(len(self.entries) - 1, j))
        self.entries.insert(j, self.entries.pop(i))

    def remove(self, i: int) -> None:
        if 0 <= i < len(self.entries):
            del self.entries[i]

    def ordered(self) -> List[Entry]:
        """What this export will actually contain, in order."""
        return [e for e in self.entries if e.include]

    def missing(self) -> List[Entry]:
        return [e for e in self.entries if e.path and not e.exists(self.base_dir)]

    def relink(self, entry: Entry, new_path: str) -> None:
        entry.path = _rel(new_path, self.base_dir)
        if entry.kind == KIND_STAGE:
            entry.title = _stage_title(entry.abs_path(self.base_dir)) or entry.title
            entry.number = _stage_number(entry.abs_path(self.base_dir)) or entry.number

    def rebase(self, new_dir: str) -> None:
        """Keep every link working when the match file itself moves."""
        old = self.base_dir
        for e in self.entries:
            if e.path:
                e.path = _rel(e.abs_path(old), new_dir)
        self.base_dir = new_dir

    # --- persistence ------------------------------------------------------
    def state(self) -> dict:
        """Plain data, for undo. base_dir is where the file is, not part of what it says."""
        d = asdict(self)
        d.pop("base_dir", None)
        d.pop("history", None)
        return d

    def to_json(self) -> str:
        d = asdict(self)
        d.pop("base_dir", None)
        return json.dumps(d, indent=1)

    @staticmethod
    def from_json(text: str, base_dir: str = "") -> "Match":
        d: Dict = json.loads(text)
        m = Match(name=d.get("name", ""), date=d.get("date", ""), club=d.get("club", ""),
                  history=d.get("history", "") or "", base_dir=base_dir)
        for ed in d.get("entries", []):
            m.entries.append(Entry(kind=ed.get("kind", KIND_STAGE), path=ed.get("path", ""),
                                   label=ed.get("label", ""), title=ed.get("title", ""),
                                   number=str(ed.get("number", "") or ""),
                                   include=bool(ed.get("include", True)),
                                   caption=bool(ed.get("caption", False)),
                                   trim_in=float(ed.get("trim_in", 0.0) or 0.0),
                                   trim_out=float(ed.get("trim_out", 0.0) or 0.0),
                                   gain=float(ed.get("gain", 1.0) if ed.get("gain") is not None else 1.0),
                                   join=transitions.from_dict(ed.get("join")),
                                   result="none" if ed.get("result") == "none" else "",
                                   after=int(ed.get("after", -1) if ed.get("after") is not None else -1)))
            e = m.entries[-1]
            if ed.get("card"):
                e.card = Intro(**{k: v for k, v in ed["card"].items() if k in Intro.__annotations__})
            if ed.get("card_join"):
                e.card_join = transitions.from_dict(ed["card_join"])
        m.closing = transitions.from_dict(d.get("closing"))
        m.styles = [q for q in d.get("styles") or [] if isinstance(q, dict)]
        # Matches saved before stages carried their number get it now, by reading the stage
        # files themselves - a few small JSON reads, and the alternative is a list of names
        # with no numbers in it until every stage is re-added by hand.
        for e in m.entries:
            if e.kind == KIND_STAGE and not e.number and e.exists(base_dir):
                e.number = _stage_number(e.abs_path(base_dir))
        i = d.get("intro") or {}
        m.intro = Intro(**{k: v for k, v in i.items() if k in Intro.__annotations__})
        if m.intro.text_pos not in TEXT_POS:
            m.intro.text_pos = "center"
        if "title_y" not in i and m.intro.text_pos in TEXT_POS:
            # a card saved before exact placement existed: keep where its words were
            m.intro.title_y = {"top": 0.16, "center": 0.40, "bottom": 0.66}[m.intro.text_pos]
            m.intro.sub_y = m.intro.title_y + 0.13
        if "title_x" not in i:
            m.intro.title_x = m.intro.sub_x = {"left": 0.07, "center": 0.5, "right": 0.93}.get(
                m.intro.text_align, 0.5)
        if m.intro.text_align not in TEXT_ALIGN:
            m.intro.text_align = "center"
        a = d.get("audio") or {}
        m.audio = Audio(**{k: v for k, v in a.items() if k in Audio.__annotations__})
        ex = d.get("export") or {}
        m.export = export_settings({k: v for k, v in ex.items() if k in ExportSettings.__annotations__})
        return m

    def save(self, path: str) -> None:
        new_dir = os.path.dirname(os.path.abspath(path))
        if self.base_dir and new_dir != self.base_dir:
            self.rebase(new_dir)
        else:
            self.base_dir = new_dir
        atomic_write(path, self.to_json())

    @staticmethod
    def load(path: str) -> "Match":
        with open(path, encoding="utf-8") as f:
            return Match.from_json(f.read(), os.path.dirname(os.path.abspath(path)))


def title_words(text: str, match: Match) -> str:
    """The title card's text with the match's own name, club and date in it."""
    for k, v in (("match", match.name), ("club", match.club), ("date", match.date)):
        text = (text or "").replace("{" + k + "}", v or "")
    return text.strip(" ·-–,") if text else ""


def title_card(match: Match) -> Intro:
    i = match.intro
    return replace(i, title=title_words(i.title, match), subtitle=title_words(i.subtitle, match)) if "{" in i.title + i.subtitle else i


def card_words(text: str, entry: Entry, match: Match, project=None) -> str:
    """A card's text with what it stands for filled in. What isn't known is left out."""
    if "{" not in (text or ""):
        return text or ""
    sh = project.tracks[0].shooter if project is not None and project.tracks else None
    name = (project.stage_name if project is not None else "") or entry.title or entry.label
    num = (project.stage_no if project is not None else "") or entry.number
    said = {"stage": vt("STAGE {0}", num) if num else name, "number": num, "name": name if num else "",
            "match": match.name, "club": match.club, "date": match.date,
            "rounds": str(project.min_shots) if project is not None and project.min_shots else "",
            "shooter": sh.name() if sh is not None else "", "division": sh.discipline if sh is not None else ""}
    for k, v in said.items():
        text = text.replace("{" + k + "}", str(v or ""))
    return text.strip(" ·-–,")


def _stage_number(path: str) -> str:
    """The stage's number, read from the stage file as cheaply as its name is."""
    try:
        with open(path, encoding="utf-8") as f:
            return str(json.load(f).get("stage_no") or "").strip()
    except (OSError, ValueError, AttributeError):
        applog.quiet("a stage in the match couldn't be read")
        return ""


def _stage_title(path: str) -> str:
    """The stage's own name, read cheaply - the list should not have to open every video."""
    stem = os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        applog.quiet("a stage in the match couldn't be read")
        return stem        # unreadable or not there yet: the list should still show something
    if d.get("stage_name"):
        return d["stage_name"]
    for t in d.get("tracks", []):
        sh = t.get("shooter") or {}
        who = (sh.get("display_name") or
               " ".join(x for x in (sh.get("first_name", ""), sh.get("last_name", "")) if x)).strip()
        if who:
            return who
    return stem


def default_name(path: str) -> str:
    base = os.path.basename(path)
    for suf in (SUFFIX, ".json"):
        if base.endswith(suf):
            return base[: -len(suf)]
    return os.path.splitext(base)[0]
