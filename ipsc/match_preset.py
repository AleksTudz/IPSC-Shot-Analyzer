"""A match film's make-up without the match: title card, sponsors, transitions, stage cards, intro and outro clips, how it is
exported, and the music if you like. Saved once, and used for the next match, where only the stages are new.

Presets are JSON files in the app's folder. The pictures, logos and the music are copied there, so that a preset still works
when the originals have been moved. Clips are pointed at where they are, since they can be very large.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import List, Optional, Sequence

from . import applog
from .autosave import atomic_write
from .folders import data_dir
from .match import KIND_CLIP, KIND_STAGE, LAST, Entry, Match

FORMAT, VERSION = "ipsc-match-preset", 1
SUFFIX = ".json"
STYLE = ("join", "card", "card_join", "result")           # what a stage has of its own in the film


def root() -> Path:
    d = data_dir() / "match presets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def file_for(name: str) -> Path:
    safe = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).split()).strip(". ")[:80]
    return root() / f"{safe or 'preset'}{SUFFIX}"


def names() -> List[str]:
    return sorted((p.name[:-len(SUFFIX)] for p in root().glob("*" + SUFFIX)), key=str.casefold)


def _keep(path: str) -> str:
    """A copy of a picture or a song, by what is in it, so that the same one is only kept once."""
    if not path or not os.path.isfile(path):
        return path
    d = root() / "files"
    if Path(path).parent == d:
        return path
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for part in iter(lambda: f.read(1 << 20), b""):
                h.update(part)
        d.mkdir(exist_ok=True)
        to = d / f"{h.hexdigest()[:10]}-{os.path.basename(path)[-60:]}"
        if not to.exists():
            shutil.copyfile(path, str(to) + ".tmp")
            os.replace(str(to) + ".tmp", to)
        return str(to)
    except OSError:
        applog.quiet("a file couldn't be copied to a match preset", major=True)
        return path


def _general(text: str, match: Match) -> str:
    """A title with this match's own name, club and date taken out, for the next one's to go in."""
    for word, said in (("match", match.name), ("club", match.club), ("date", match.date)):
        if len((said or "").strip()) > 1:
            text = re.sub(re.escape(said.strip()), "{" + word + "}", text or "", flags=re.I)
    return text


def where(match: Match, entry: Entry) -> int:
    """How many stages come before a clip, or LAST when all of them do."""
    i = next(n for n, e in enumerate(match.entries) if e is entry)
    before = sum(e.kind == KIND_STAGE for e in match.entries[:i])
    return LAST if before and before == sum(e.kind == KIND_STAGE for e in match.entries) else before


def to_dict(match: Match, clips: Optional[Sequence[Entry]] = None, music: bool = False) -> dict:
    """clips: the ones to take along. Left out, it is those before the first stage and after the last. music: the song and
    the sound levels too."""
    if clips is None:
        clips = [e for e in match.entries if e.kind == KIND_CLIP and where(match, e) in (0, LAST)]
    intro = asdict(match.intro)
    intro["title"], intro["subtitle"] = _general(match.intro.title, match), _general(match.intro.subtitle, match)
    intro["image"] = _keep(intro["image"])
    intro["logos"] = [_keep(p) for p in intro["logos"]]
    audio = asdict(match.audio)
    audio["path"] = _keep(audio["path"]) if music else ""
    styles = []
    for e in match.entries:
        if e.kind == KIND_STAGE:
            d = asdict(e)
            d["card"]["image"] = _keep(d["card"]["image"])
            styles.append({k: d[k] for k in STYLE})
    kept = []
    for e in match.entries:
        if any(e is c for c in clips):
            d = asdict(e)
            d["path"], d["after"] = e.abs_path(match.base_dir), where(match, e)
            d["card"]["image"] = _keep(d["card"]["image"])
            kept.append(d)
    return {"format": FORMAT, "version": VERSION, "club": match.club, "intro": intro, "audio": audio if music else None,
            "export": asdict(match.export), "closing": asdict(match.closing), "styles": styles, "clips": kept}


def save(name: str, match: Match, clips: Optional[Sequence[Entry]] = None, music: bool = False) -> Path:
    p = file_for(name)
    atomic_write(str(p), json.dumps(to_dict(match, clips, music), ensure_ascii=False, indent=1))
    return p


def load(name: str) -> dict:
    """Raises ValueError or OSError when it can't be used."""
    d = json.loads(file_for(name).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError("not a match preset")
    return d


def delete(name: str) -> None:
    """Only the preset. The pictures stay, since matches made with it use them."""
    file_for(name).unlink(missing_ok=True)


def apply(preset: dict, match: Match) -> None:
    """Give a match this make-up. Its stages stay, in their order, and so do its name, date and clips."""
    p = Match.from_json(json.dumps({k: preset.get(k) for k in ("intro", "audio", "export", "closing")}
                                   | {"entries": preset.get("clips") or []}), "")
    match.intro, match.export, match.closing = p.intro, p.export, p.closing
    if preset.get("audio"):                    # without it, the match keeps the music it has
        match.audio = p.audio
    match.club = match.club or preset.get("club", "")
    match.styles = copy.deepcopy(preset.get("styles") or [])
    # the clips of a preset that was used before this one go; those the user added stay
    match.entries = [e for e in match.entries if e.kind == KIND_STAGE or e.after < 0]
    n = 0
    for e in match.entries:
        if e.kind == KIND_STAGE:
            match.dress(e, n)
            n += 1
    for c in reversed([c for c in p.entries if c.after == 0]):
        match.entries.insert(0, c)
    for c in (c for c in p.entries if c.after != 0):
        match.entries.insert(match.place_for(c.after), c)
