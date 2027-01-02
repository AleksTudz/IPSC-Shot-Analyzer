"""Is there a newer version on GitHub, and may this one still be used?

Asks for the list of published releases, nothing else, and sends nothing about the user. A release makes itself
mandatory with a line of its own in its notes:

    MANDATORY UPDATE

Every version older than that release then refuses to start. Take the line away and they start again. It has effect only
once that release, or a newer one, has a file for the computer at hand, so nobody is locked out while the files are
still being built. What was last heard is remembered: being offline doesn't open a version that has been closed.
"""
from __future__ import annotations

import json
import os
import platform
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Tuple

from . import __version__, applog, net
from .folders import data_dir

# By number and not by name: a user name on GitHub can be changed, and the old one taken over by somebody else.
REPO = 1505620188
API = f"https://api.github.com/repositories/{REPO}/releases?per_page=50"
BY_NAME = "https://api.github.com/repos/AleksTudz/IPSC-Shot-Analyzer"
NOTES = "https://raw.githubusercontent.com/{0}/{1}/CHANGELOG.md"
PAGE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/releases/tag/([\w.+-]+)")
MANDATORY = re.compile(r"^[\s>#*_`-]*mandatory update[\s*_`.!]*$", re.I | re.M)
TIMEOUT = 8.0
LIMIT = 4_000_000

Version = Tuple[int, int, int]


def version(text: str) -> Optional[Version]:
    m = re.match(r"\s*v?(\d+)\.(\d+)(?:\.(\d+))?(?![\d.])", str(text or ""))
    return (int(m[1]), int(m[2]), int(m[3] or 0)) if m else None


def name(v: Version) -> str:
    return ".".join(map(str, v))


def fits(file: str, system: str = "", machine: str = "") -> bool:
    """Whether a release's file is for this kind of computer."""
    f, system = file.lower(), system or sys.platform
    if system.startswith("win"):
        return f.endswith(".exe")
    if system == "darwin":
        arm = (machine or platform.machine()).lower() in ("arm64", "aarch64")
        return f.endswith(".dmg") and (("arm64" in f) == arm)
    return f.endswith((".deb", ".appimage"))


@dataclass
class Release:
    version: Version
    page: str
    notes: str
    mandatory: bool
    ready: bool                     # has a file for this computer


@dataclass
class News:
    latest: Optional[Release]       # the newest one that is newer than this app and can be installed here
    required: Optional[Version]     # this app is older than this one, which has to be used
    between: List[Release]          # every newer release up to the latest, newest first


def read(raw, here: str = __version__, system: str = "", machine: str = "") -> News:
    """What GitHub's list of releases means for this version."""
    now, out = version(here), []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        v, page, notes = version(r.get("tag_name")), str(r.get("html_url") or ""), str(r.get("body") or "")
        if v is None or v <= now or not PAGE.fullmatch(page):
            continue
        files = [str(a.get("name") or "") for a in r.get("assets") or [] if a.get("state", "uploaded") == "uploaded"]
        out.append(Release(v, page, notes.replace("\r\n", "\n"), bool(MANDATORY.search(notes.replace("\r\n", "\n"))),
                           any(fits(f, system, machine) for f in files)))
    out.sort(key=lambda q: q.version, reverse=True)
    latest = next((q for q in out if q.ready), None)
    upto = [q for q in out if latest and q.version <= latest.version]
    return News(latest, next((q.version for q in upto if q.mandatory), None), upto)


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "IPSC-Shot-Analyzer", "Accept": "application/vnd.github+json"
                                               if "api." in url else "text/plain"})
    with urllib.request.urlopen(req, timeout=timeout, context=net.context()) as r:
        return r.read(LIMIT)


def look(timeout: float = TIMEOUT) -> News:
    """Ask GitHub. Raises OSError or ValueError when that can't be done."""
    try:
        raw = json.loads(_get(API, timeout).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code != 404 or json.loads(_get(BY_NAME, timeout).decode("utf-8")).get("id") != REPO:
            raise                               # by name only if it is still the same project
        raw = json.loads(_get(BY_NAME + "/releases?per_page=50", timeout).decode("utf-8"))
    if not isinstance(raw, list):
        raise ValueError("not a list of releases")
    news = read(raw)
    remember(news)
    return news


# ------------------------------------------------------------------ what was last heard
def _file():
    return data_dir() / "updates.json"


def _kept() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        applog.quiet("the notes on new versions couldn't be read")
        return {}


def _keep(**new) -> None:
    d = {**_kept(), **new}
    tmp = str(_file()) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1)
        os.replace(tmp, _file())
    except OSError:
        applog.quiet("the notes on new versions couldn't be saved")


def remember(news: News) -> None:
    _keep(required=name(news.required) if news.required else "", page=news.latest.page if news.latest else "")


def closed() -> Optional[News]:
    """This version was closed the last time the app could ask."""
    d = _kept()
    v, page = version(d.get("required")), str(d.get("page") or "")
    if v is None or v <= version(__version__) or not PAGE.fullmatch(page):
        return None
    r = Release(version(PAGE.fullmatch(page)[2]) or v, page, "", True, True)
    return News(r, v, [r])


def ignore(v: Version) -> None:
    _keep(ignored=name(v))


def ignored(v: Version) -> bool:
    last = version(_kept().get("ignored"))
    return last is not None and v <= last


# ------------------------------------------------------------------ what is new
def changelog(news: News, timeout: float = TIMEOUT) -> str:
    """The changelog from the version after this one to the latest, or else the releases' own notes. Markdown."""
    m = PAGE.fullmatch(news.latest.page)
    try:
        text = since(_get(NOTES.format(m[1], m[2]), timeout).decode("utf-8", "replace"), version(__version__), news.latest.version)
        if text:
            return text
    except (OSError, ValueError):
        pass
    return "\n\n".join(f"## {name(r.version)}\n\n{MANDATORY.sub('', r.notes).strip()}" for r in news.between)


def since(text: str, after: Version, upto: Version) -> str:
    out = []
    for part in re.split(r"^(?=## \[)", text, flags=re.M):
        m = re.match(r"## \[([^\]]+)\](.*)", part)
        v = version(m[1]) if m else None
        if v and after < v <= upto:
            out.append(re.sub(r"^## \[([^\]]+)\]", r"## \1", part, count=1).strip())
    return "\n\n".join(out)
