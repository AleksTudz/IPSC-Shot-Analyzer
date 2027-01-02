"""Overlays as files, one for each format if you like, and a folder of them for each shooter.

An overlay file is plain JSON: the theme (colours, elements, result screen), the pictures it uses, and, when there are
several, one theme for each export preset. It can be sent to somebody else or edited by hand.

Each saved shooter has a folder. What lies in it is used by itself: for a new stage, and for an export to a format that the
stage has no overlay of its own for. A picture can lie there too. It is then your design, with the app's figures on top.
"""
from __future__ import annotations

import base64
import copy
import json
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import applog, outputs
from .folders import data_dir
from .theme import Asset, Element, Theme, default_theme, upright_elements

FORMAT, VERSION = "ipsc-overlay", 1
SUFFIX = ".ipscoverlay.json"
PICTURES = (".png", ".webp", ".svg", ".jpg", ".jpeg")
UPRIGHT = "9:16"


# ------------------------------------------------------------------ files
@dataclass
class Bundle:
    """What an overlay file holds."""
    theme: Theme
    presets: Dict[str, Theme] = field(default_factory=dict)
    assets: Dict[str, Asset] = field(default_factory=dict)
    preset: str = ""              # the one format the whole file is meant for, if it is


def dumps(theme: Theme, assets: Dict[str, Asset], presets: Optional[Dict[str, Theme]] = None, preset: str = "") -> str:
    d = {"format": FORMAT, "version": VERSION, "name": theme.name, "preset": preset, "theme": theme.to_dict(),
         "presets": {k: t.to_dict() for k, t in (presets or {}).items()}}
    said = json.dumps(d)                       # the pictures that are used go along, and no others
    d["assets"] = {k: {"name": a.name, "data": a.data, "id": k} for k, a in assets.items() if k in said}
    return json.dumps(d, ensure_ascii=False, indent=1)


def loads(text: str) -> Bundle:
    """From a file of this kind, or an overlay theme from an older version. Raises ValueError if it is neither."""
    d = json.loads(text)
    if not isinstance(d, dict) or not isinstance(d.get("theme", d), dict) or not (
            "theme" in d or "elements" in d or "colors" in d):
        raise ValueError("not an overlay file")
    assets = {}
    for k, a in (d.get("assets") or {}).items():
        base64.b64decode(a["data"], validate=True)
        assets[k] = Asset(name=str(a.get("name", "")), data=a["data"], id=k)
    return Bundle(Theme.from_dict(d.get("theme", d)),
                  {k: Theme.from_dict(t) for k, t in (d.get("presets") or {}).items() if k in KEYS},
                  assets, d.get("preset", "") if d.get("preset") in KEYS else "")


KEYS = [p.key for p in outputs.PRESETS if p.key != outputs.CUSTOM]


def canvas_of(preset: str) -> str:
    return UPRIGHT if outputs.by_key(preset).aspect == UPRIGHT else ""


def save(path, text: str) -> None:
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# ------------------------------------------------------------------ the folders
def root() -> Path:
    return data_dir() / "overlays"


def folder_name(first: str, last: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", f"{first} {last}")
    return " ".join(name.split()).strip(". ")[:80]


def folder(first: str, last: str, make: bool = False) -> Optional[Path]:
    """A shooter's folder, or None when there isn't one (or no name to have one by)."""
    name = folder_name(first, last)
    if not name:
        return None
    d = root() / name
    if make:
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            applog.quiet("the folder for a shooter's overlays couldn't be made", major=True)
            return None
    return d if d.is_dir() else None


def renamed(old: Tuple[str, str], new: Tuple[str, str]) -> None:
    """The folder follows when a shooter gets another name. Never over one that is there already."""
    was, now = folder(*old), folder_name(*new)
    if was is not None and now and not (root() / now).exists():
        try:
            was.rename(root() / now)
        except OSError:
            applog.quiet("the folder for a shooter's overlays couldn't be renamed", major=True)
    folder(*new, make=True)


@dataclass
class Found:
    path: Path
    preset: str                   # the format it is for, or ""
    canvas: str                   # "" for wide, "9:16" for upright
    inside: Tuple[str, ...] = ()  # formats it holds an overlay for besides

    @property
    def picture(self) -> bool:
        return self.path.suffix.lower() in PICTURES


_seen: Dict[Tuple[str, float, int], Optional[Found]] = {}


def _named_for(name: str) -> str:
    """The preset a file's name says it is for: instagram.png, "youtube 2.json"."""
    words = re.split(r"[^a-z0-9]+", name.lower())
    return next((k for k in KEYS if k in words), "youtube4k" if "4k" in words else "")


def look(path: Path) -> Optional[Found]:
    """What kind of overlay a file is, or None when it isn't one."""
    st = path.stat()
    key = (str(path), st.st_mtime, st.st_size)
    if key not in _seen:
        got = None
        try:
            if path.suffix.lower() in PICTURES:
                from PySide6.QtGui import QImageReader
                size = QImageReader(str(path)).size()
                if size.isValid() and size.height() > 0:
                    canvas = UPRIGHT if size.width() < size.height() else ""
                    named = _named_for(path.stem)
                    got = Found(path, named if named and canvas_of(named) == canvas else "", canvas)
            elif path.name.endswith(".json"):
                b = loads(path.read_text(encoding="utf-8"))
                named = b.preset or _named_for(path.name.split(".")[0])
                got = Found(path, named if named and canvas_of(named) == b.theme.canvas else "", b.theme.canvas, tuple(b.presets))
        except Exception as e:  # noqa: BLE001 - somebody's own file, of any kind
            applog.warn("an overlay in the shooter's folder can't be read: %s: %s", path.name, e)
        _seen[key] = got
    return _seen[key]


def files(d: Optional[Path]) -> List[Found]:
    if d is None:
        return []
    got = [look(p) for p in sorted(d.iterdir()) if p.is_file() and not p.name.startswith(".")]
    return [f for f in got if f is not None]


def pick(d: Optional[Path], preset: str) -> Optional[Found]:
    """The one in a folder for this format: made for it, else any of the right shape. Never one of the other shape."""
    canvas = canvas_of(preset)
    best = None
    for f in files(d):
        rank = 4 if f.preset == preset else 3 if preset in f.inside else 2 if f.canvas == canvas and not f.preset else \
            1 if f.canvas == canvas else 0
        when = f.path.stat().st_mtime
        if rank and (best is None or (rank, when) > best[0]):
            best = (rank, when), f
    return best[1] if best else None


def design(asset_id: str) -> Element:
    return Element("design", 0.0, 0.0, params={"source": "asset:" + asset_id, "fit": "stretch", "when": "always"})


def opened(f: Found, preset: str, like: Theme) -> Tuple[Theme, Dict[str, Asset]]:
    """The overlay in a file. A picture is laid under the figures as they are in `like`, or an upright layout of them."""
    if f.picture:
        a = Asset.from_file(str(f.path))
        t = copy.deepcopy(like) if like.canvas == f.canvas else for_shape(like, f.canvas)
        t.elements = [design(a.id)] + [e for e in t.elements if e.kind != "design"]
        return t, {a.id: a}
    b = loads(f.path.read_text(encoding="utf-8"))
    return b.presets.get(preset, b.theme), b.assets


def for_shape(like: Theme, canvas: str) -> Theme:
    """The same colours and style, with the elements laid out for the other shape."""
    t = copy.deepcopy(like)
    t.canvas = canvas
    t.elements = upright_elements() if canvas == UPRIGHT else default_theme().elements
    t.end.elements = []
    if t.end.mode == "free":
        t.end.mode = "card"
    return t


# ------------------------------------------------------------------ which one is used
def _folder_of(project) -> Optional[Path]:
    sh = project.tracks[0].shooter if project.tracks else None
    return folder(sh.first_name, sh.last_name) if sh is not None else None


def which(project, preset: str = "") -> Tuple[str, Optional[Found]]:
    """Where the overlay for an export comes from: "own" (made for this format in the stage), "stage" or "folder"."""
    preset = preset or project.export.preset
    if preset in project.overlays:
        return "own", None
    fits = project.theme.canvas == canvas_of(preset)
    f = pick(_folder_of(project), preset)
    if f is None or fits and (not project.overlay_file or f.path.name == project.overlay_file):
        return "stage", None                   # what the stage itself has, if only because there is nothing else
    return "folder", f


def for_export(project, preset: str = ""):
    """The stage with the overlay that this format is to have. The stage itself is left as it is."""
    preset = preset or project.export.preset
    how, f = which(project, preset)
    if how == "own":
        return replace(project, theme=project.overlays[preset])
    if how == "folder":
        try:
            t, assets = opened(f, preset, project.theme)
            return replace(project, theme=t, assets={**project.assets, **assets})
        except Exception:  # noqa: BLE001 - it was readable a moment ago; the stage's own will do
            applog.quiet("the shooter's overlay couldn't be used for the export", major=True)
    return project


def adopt(project, new: bool) -> bool:
    """Give a stage the overlay from its shooter's folder: a new stage, or one that had it from another shooter's."""
    if not new and not project.overlay_file:
        return False
    d = _folder_of(project)
    wide = project.export.preset if not canvas_of(project.export.preset) else "youtube"
    f = pick(d, wide)
    if f is None or not new and (d / project.overlay_file).is_file():
        return False
    try:
        t, assets = opened(f, wide, project.theme)
    except Exception:  # noqa: BLE001
        applog.quiet("the shooter's overlay couldn't be used", major=True)
        return False
    project.theme, project.overlay_file = t, f.path.name
    project.assets.update(assets)
    return True


def file_for(d: Path, preset: str) -> Path:
    return d / f"{preset or 'overlay'}{SUFFIX}"


# ------------------------------------------------------------------ the boxes in a design
def boxes(img) -> List[Tuple[float, float, float, float]]:
    """The empty panels in a picture, as parts of its width and height: even areas with straight sides, large enough to
    have a figure put in them."""
    import cv2
    import numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    if img is None or img.isNull():
        return []
    im = img.convertToFormat(QImage.Format_RGBA8888)
    k = min(1.0, 960.0 / max(im.width(), im.height()))
    if k < 1:
        im = im.scaled(max(1, int(im.width() * k)), max(1, int(im.height() * k)), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    w, h = im.width(), im.height()
    a = np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, :w * 4].reshape(h, w, 4).astype(np.int16)
    # colour over grey, and how solid it is: a dark see-through panel has to stand out from nothing at all
    al = a[:, :, 3:4]
    flat = np.concatenate([(a[:, :, :3] * al + 128 * (255 - al)) // 255, al], axis=2).astype(np.uint8)
    edge = np.zeros((h, w), np.uint8)
    for c in range(4):
        edge |= cv2.morphologyEx(flat[:, :, c], cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) // 14
    seen = (flat[:, :, 3] > 12).astype(np.uint8)
    even = ((edge == 0) & (seen > 0)).astype(np.uint8)
    n, _lab, st, _c = cv2.connectedComponentsWithStats(even, connectivity=4)
    out = []
    for x, y, bw, bh, area in st[1:]:
        if bw < 0.035 * w or bh < 0.018 * h or bw > 0.97 * w and bh > 0.5 * h or area < 0.72 * bw * bh:
            continue
        out.append((x / w, y / h, bw / w, bh / h))
    return sorted(out, key=lambda b: b[2] * b[3])
