"""Public Shoot'n Score It results – no account needed.

Uses the results pages that SSI shows to anyone for matches with public results:
  /ipsc/results/match/{id}/selection/        list of stages and their result pages
  /ipsc/results/stage/{stage}/…/             per-stage table: time, points, hit factor, name, division, club

These pages have the stage time, points and hit factor, but NOT the hit breakdown
(A/C/D/M, no-shoots, procedurals). Those are pasted in by the user, see ssi_paste.py.

Checked, in case it comes up again: the hit breakdown is NOT on any page this module may read.
Neither /ipsc/results/stage/{id}/combined/ nor the per-division /ipsc/results/stage/{id}/div/{d}/
carries A/C/D columns - both stop at STAGE %, STAGE PTS, HIT FACTOR, PTS and TIME.

The per-stage page at /event/stage/{ct}/{id}/ DOES show every competitor's hits - a Scores table with
Name, HF, TIME, PTS, A, C, D, M, PROC, NS, VRF - and it is readable without logging in. It is still
not ours to fetch. shootnscoreit.com's robots.txt disallows it for every client, not just for AI
crawlers:

    User-agent: *
    Disallow: /event/participant/
    Disallow: /event/squad/
    Disallow: /event/team/
    Disallow: /event/stage/        <- the page with the hits

That is the site asking automated clients to stay off those paths, and this app would be one. The
robots.txt comments say the blocks went up because crawlers were costing a login-gated scoring site
real bandwidth. Ignoring it risks getting the user's address blocked.

So: a human reads that stage page in their own browser, copies the table and pastes it into the app.
It just cannot be this module fetching it. (Up to 1.50 the hits could also come from SSI's API with the
user's own key. It was taken out, as it gave nothing that can't be had this way.)

Pages are read politely: on request only, one at a time, each page fetched once per session.
Columns are found by their header text, not by position, so small layout changes don't break it.
"""
from __future__ import annotations

import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple

from . import applog, net
from .i18n import tr as _tr

BASE = "https://shootnscoreit.com"
MATCH_URL_RE = re.compile(r"shootnscoreit\.com/event/(\d+)/(\d+)", re.I)


class SSIError(Exception):
    """Anything that went wrong talking to SSI, with a message fit for the user."""


def parse_match_url(url: str) -> Tuple[int, str]:
    """'https://shootnscoreit.com/event/22/26547/' -> (22, '26547')."""
    m = MATCH_URL_RE.search(url or "")
    if not m:
        raise SSIError(_tr("That doesn't look like a Shoot'n Score It match link.\n"
                       "It should look like https://shootnscoreit.com/event/22/12345/"))
    return int(m.group(1)), m.group(2)


TIMEOUT = 25.0
USER_AGENT = "IPSC-Shot-Analyzer (desktop; reads public results on request)"


@dataclass
class PublicStage:
    id: str
    number: int
    name: str
    result_urls: List[Tuple[str, str]] = field(default_factory=list)   # (label, url), divisions first
    combined_url: str = ""


@dataclass
class PublicRow:
    first_name: str
    last_name: str
    division: str = ""
    power_factor: str = ""        # "Major"/"Minor" when the division carries a +/- marker
    category: str = ""
    club: str = ""               # shown when picking a shooter; never written to the stage
    comb_place: int = 0          # from the combined page, when the match publishes one
    comb_of: int = 0
    points: Optional[float] = None
    time: Optional[float] = None
    hit_factor: Optional[float] = None
    stage_pct: Optional[float] = None
    place: str = ""

    @property
    def label(self) -> str:
        return " · ".join(x for x in (f"{self.first_name} {self.last_name}".strip(), self.division, self.club) if x)


@dataclass
class PublicMatch:
    id: str
    name: str
    stages: List[PublicStage]


def _norm(s: str) -> str:
    """Case-, accent- and space-insensitive form for matching names and headers."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[\s_.]+", "", s).casefold()


def _num(s: str) -> Optional[float]:
    s = (s or "").strip().replace(",", ".").rstrip("s%").strip()
    try:
        return float(s)
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------
# tiny HTML readers (stdlib only)
# ------------------------------------------------------------------------------------------
class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: List[Tuple[str, str]] = []
        self._href, self._text = None, []
        self.title, self._in_title = "", False
        self.h: List[str] = []
        self._in_h = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []
        elif tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2"):
            self._in_h, self._htext = True, []

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None
        elif tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2") and self._in_h:
            self._in_h = False
            self.h.append(" ".join("".join(self._htext).split()))

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)
        if self._in_title:
            self.title += data
        if self._in_h:
            self._htext.append(data)


class _Tables(HTMLParser):
    """All tables as lists of rows of cell texts (<br> becomes a space)."""

    def __init__(self):
        super().__init__()
        self.tables: List[List[List[str]]] = []
        self._depth = 0
        self._row: Optional[List[str]] = None
        self._cell: Optional[List[str]] = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._depth += 1
            self.tables.append([])
        elif tag == "tr" and self._depth:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row and self.tables:
                self.tables[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


# header text -> field; matched after _norm()
COLUMNS = {
    "stage%": "stage_pct", "stagepct": "stage_pct", "hitfactor": "hit_factor", "hf": "hit_factor",
    "pts": "points", "points": "points", "time": "time", "firstname": "first_name", "lastname": "last_name",
    "div": "division", "division": "division", "cat": "category", "category": "category", "club": "club",
}


def parse_stage_table(html: str) -> List[PublicRow]:
    p = _Tables()
    p.feed(html)
    for table in p.tables:
        if not table:
            continue
        cols = {}
        for k, h in enumerate(table[0]):
            key = COLUMNS.get(_norm(h))
            if key and key not in cols:        # 'STAGE PTS' isn't 'PTS'; first exact match wins
                cols[key] = k
        if not {"time", "first_name", "last_name"} <= set(cols):
            continue
        rows = []
        for r in table[1:]:
            if len(r) < len(table[0]) - 1:
                continue
            g = lambda f: r[cols[f]] if f in cols and cols[f] < len(r) else ""   # noqa: E731
            div = g("division")
            pf = ""
            m = re.match(r"^(.*?)\s*([+-])$", div)
            if m:                              # e.g. 'Production-' / 'Open+': minor / major marker
                div, pf = m.group(1).strip(), "Major" if m.group(2) == "+" else "Minor"
            cat = g("category")
            rows.append(PublicRow(first_name=g("first_name"), last_name=g("last_name"), division=div,
                                  power_factor=pf, category="" if cat.startswith("-") else cat, club=g("club").strip("-"),
                                  points=_num(g("points")), time=_num(g("time")), hit_factor=_num(g("hit_factor")),
                                  stage_pct=_num(g("stage_pct")), place=r[0] if r else ""))
        if rows:
            return rows
    applog.warn("no results table was recognised. Tables: %s", "; ".join(
        f"{len(t)} rows of {len(t[0])}, known headings: {[q for q in map(_norm, t[0]) if q in COLUMNS] or 'none'}" for t in p.tables[:5] if t) or "none")
    raise SSIError(_tr("Couldn't read the results table on Shoot'n Score It – the page layout may have changed."))


def parse_selection(html: str) -> Tuple[str, List[PublicStage]]:
    p = _Links()
    p.feed(html)
    stages: Dict[str, PublicStage] = {}
    order: List[str] = []
    current: Optional[PublicStage] = None
    for href, text in p.links:
        if not href:
            continue
        m = re.search(r"/event/stage/\d+/(\d+)/?", href)
        if m:
            sid = m.group(1)
            if sid not in stages:
                # "3 Jingle all the steel", "3. Jingle…", and "Stage 3 - Jingle…" all mean
                # the same thing, and the number has to come off either way: it is shown in
                # its own tab on the overlay, so leaving it on the name prints it twice.
                mm = re.match(r"^\s*(?:stage|bana)?\s*(\d+)\s*[.:)\-\u2013\u2014]?\s*(.*)$",
                              text, re.I)
                num, name = (int(mm.group(1)), mm.group(2).strip()) if mm else (len(order) + 1, text)
                stages[sid] = PublicStage(id=sid, number=num, name=name)
                order.append(sid)
            current = stages[sid]
            continue
        m = re.search(r"/ipsc/results/stage/(\d+)/(.*)", href)
        if m:
            sid, rest = m.group(1), m.group(2)
            st = stages.get(sid) or current
            if st is None:
                continue
            url = href if href.startswith("http") else BASE + href
            if "combined" in rest or _norm(text) == "combined":
                st.combined_url = st.combined_url or url
            elif "/cat/" not in rest:
                st.result_urls.append((text, url))
    title = " ".join(p.title.split())
    # Headings on these pages read "1. Nightmare Before Christmas stage results", so one is
    # worth having once the stage number and the word results are off it; the browser-tab
    # title is the last resort, and may say nothing useful at all.
    name = next((n for n in (_usable_title(h) for h in list(p.h) + [title]) if n), title)
    return name, [stages[s] for s in order]


# ------------------------------------------------------------------------------------------
# fetching
# ------------------------------------------------------------------------------------------
class PublicClient:
    _lock = threading.Lock()

    def __init__(self, base: str = BASE):
        self.base = base.rstrip("/")
        self._pages: Dict[str, str] = {}

    def _get(self, url: str) -> str:
        if url.startswith(BASE) and self.base != BASE:
            url = self.base + url[len(BASE):]
        if url in self._pages:
            return self._pages[url]
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
        with PublicClient._lock:                     # one page at a time
            began = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT, context=net.context()) as r:
                    html = r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    raise SSIError(_tr("These results aren't public. Open the stage page in your browser and paste the scores instead.")) from e
                if e.code == 404:
                    raise SSIError(_tr("Shoot'n Score It has no public results at that link.")) from e
                if e.code in (429, 503):
                    raise SSIError(_tr("Shoot'n Score It is busy – try again in a minute.")) from e
                raise SSIError(_tr("Shoot'n Score It answered HTTP {0}.", e.code)) from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                raise SSIError(_tr("Couldn't reach shootnscoreit.com ({0}).", getattr(e, 'reason', e))) from e
            finally:
                e = sys.exc_info()[1]
                if e is not None:                    # the message for the user says what to do, this says what happened
                    r = net.root(e)
                    applog.warn("couldn't fetch %s after %.1f s: %s: %s%s", url, time.monotonic() - began, type(r).__name__, r,
                                f" (error {r.winerror})" if getattr(r, "winerror", None) else "")
        applog.step("fetched", url=url, took=f"{time.monotonic() - began:.1f}s", chars=len(html))
        self._pages[url] = html
        return html

    def match(self, url: str) -> PublicMatch:
        ct, mid = parse_match_url(url)
        name, stages = parse_selection(self._get(f"{self.base}/ipsc/results/match/{mid}/selection/"))
        applog.step("match read", stages=len(stages), with_results=sum(bool(s.result_urls or s.combined_url) for s in stages))
        if not stages:
            applog.warn("no stages found on the page of match %s. Its heading: %s", mid, name[:80] or "none")
            raise SSIError(_tr("No public stage results for this match (yet)."))
        return PublicMatch(id=mid, name=name, stages=sorted(stages, key=lambda s: s.number))

    def stage_rows(self, stage: PublicStage) -> List[PublicRow]:
        """Everyone's result on this stage, from each division's page where there is one.

        The per-division pages are preferred over the combined one even when both exist.
        They carry the division on every row, and between them they cover the same field, so
        nothing is lost by reading them instead. A field whose rows have no division on them
        cannot be split into divisions at all, and the shooter is then ranked against
        everybody - which is how a stage win in Optics was reported as second.
        """
        urls = list(stage.result_urls) or [("", stage.combined_url)]
        rows: List[PublicRow] = []
        seen = set()
        for label, u in urls:
            try:
                got = parse_stage_table(self._get(u))
            except SSIError:
                applog.quiet("a division's results couldn't be read")
                if stage.combined_url and stage.combined_url not in [u2 for _, u2 in urls]:
                    urls.append(("", stage.combined_url))            # a division page failed: fall back
                continue
            for r in got:
                # Belt and braces: these pages do carry a DIV column, but a page that omits
                # it would otherwise contribute rows with no division, and those rows drag
                # the division ranking back out to the whole field. The link that led here
                # names the division, so it stands in when the column has nothing to say.
                if not r.division and label:
                    r.division = _division_from_label(label)
                k = (_norm(r.first_name), _norm(r.last_name), r.division)
                if k not in seen:
                    seen.add(k)
                    rows.append(r)
        if not rows:
            raise SSIError(_tr("No public results for stage {0}.", stage.number))
        self._add_combined(stage, rows)
        return rows

    def _add_combined(self, stage: PublicStage, rows: List[PublicRow]) -> None:
        """Where everyone came across all divisions, from the match's own combined page.

        The combined standing is published rather than inferred, so it is read off that page
        instead of being worked out again from the divisions - the match decides how it ranks
        its own field, and ties especially.
        """
        if not stage.combined_url:
            return
        try:
            comb = parse_stage_table(self._get(stage.combined_url))
        except SSIError:
            applog.quiet("the combined results couldn't be read")
            return
        if not comb:
            return
        by_name = {(_norm(r.first_name), _norm(r.last_name)): r for r in rows}
        total = len(comb)
        for i, c in enumerate(comb, 1):
            r = by_name.get((_norm(c.first_name), _norm(c.last_name)))
            if r is None:
                continue
            place = int(c.place) if str(c.place).strip().isdigit() else i
            r.comb_place, r.comb_of = place, total

    @staticmethod
    def find(rows: List[PublicRow], first: str, last: str) -> Optional[PublicRow]:
        f, l_ = _norm(first), _norm(last)
        exact = [r for r in rows if _norm(r.first_name) == f and _norm(r.last_name) == l_]
        if exact:
            return exact[0]
        return next((r for r in rows if _norm(r.last_name) == l_ and _norm(r.first_name).startswith(f[:1])), None)


_TITLE_LEAD = re.compile(
    r"^\s*(?:ssi\s+)?(?:results?|resultat)\s+(?:for|för|från)\s+", re.I)
_TITLE_NUM = re.compile(r"^\s*\d+\s*[.:)\-]\s*")
_TITLE_TAIL = re.compile(
    r"(?:\s*[-\u2013\u2014:]\s*(?:stage|bana)?\s*\d+\s*|\s+(?:stage|bana)?\s*results?\s*|\s+resultat\s*)$",
    re.I)
_TITLE_GENERIC = {"ssi", "shootnscoreit", "stage", "results", "result", "resultat", "match"}


_LABEL_NOISE = re.compile(r"\b(?:results?|resultat|stage|bana)\b", re.I)


def _division_from_label(label: str) -> str:
    """The division a results link stands for, from the text of the link."""
    s = _LABEL_NOISE.sub(" ", " ".join((label or "").split()))
    s = re.sub(r"^\s*\d+\s*", "", " ".join(s.split()))      # "Stage 3 Open" -> "Open"
    return s.strip(" -\u2013\u2014:\u00b7|")


def _match_title(raw: str) -> str:
    """The match's name, out of whatever the page called itself.

    The page falls back to its own title when it has no usable heading, and that title is
    written for a browser tab rather than for a video: "SSI results for Smedjans Xmas - 3"
    is the results page for stage 3, not the name of the match. The boilerplate and the
    stage number come off; if that leaves nothing, the original is better than blank.
    """
    s = " ".join((raw or "").split())
    out = _TITLE_NUM.sub("", _TITLE_LEAD.sub("", s))
    for _ in range(3):                 # "… stage results - 3" sheds a piece at a time
        trimmed = _TITLE_TAIL.sub("", out).strip(" -\u2013\u2014:·|")
        if trimmed == out:
            break
        out = trimmed
    return out or s


def _usable_title(raw: str) -> str:
    """A cleaned page title, or "" if what is left says nothing about which match this is."""
    out = _match_title(raw)
    return "" if _norm(out) in _TITLE_GENERIC or len(out) < 3 else out


def _rank_key(r: PublicRow) -> float:
    """What a stage is ranked on, best first: hit factor, else the stage percentage, else points."""
    for v in (r.hit_factor, r.stage_pct, r.points):
        if v is not None:
            return float(v)
    return -1.0


def placings(rows: List[PublicRow], row: PublicRow) -> Tuple[int, int, int, int]:
    """(place in their division, out of, place combined, out of) on this stage.

    Worked out from the hit factors rather than read off the page's own place column: the
    column means "in this division" on a division page and "overall" on the combined one,
    and which page the rows came from depends on what the match published. Ranking the rows
    we have gives the same answer whichever it was.
    """
    def rank(subset: List[PublicRow]) -> Tuple[int, int]:
        ordered = sorted(subset, key=_rank_key, reverse=True)
        for i, r in enumerate(ordered, 1):
            if r is row:
                return i, len(ordered)
        return 0, len(ordered)

    # The combined standing is the match's own if it published one; otherwise the field we
    # have is all there is to rank against.
    comb_place, comb_of = (row.comb_place, row.comb_of) if row.comb_place else rank(rows)
    if not row.division:
        # Without a division there is no division to place them in. Ranking them against the
        # whole field and calling it their division's result is worse than saying nothing:
        # it reads as a real placing and is wrong by however many other divisions shot the
        # stage. Divisions are matched whole, so Optics and Production Optics stay apart.
        return 0, 0, comb_place, comb_of
    same = [r for r in rows if _norm(r.division) == _norm(row.division)]
    div_place, div_of = rank(same)
    return div_place, div_of, comb_place, comb_of


def best_hit_factor(rows: List[PublicRow], row: PublicRow) -> float:
    """The winning hit factor in this shooter's division, or 0 if it can't be told."""
    if not row.division:
        return 0.0
    return max([float(r.hit_factor) for r in rows
                if r.hit_factor is not None and _norm(r.division) == _norm(row.division)] + [0.0])


def field_hit_factors(rows: List[PublicRow], row: PublicRow) -> List[float]:
    """Everyone else's hit factor in this shooter's division, best first."""
    if not row.division:
        return []
    return sorted((float(r.hit_factor) for r in rows if r is not row and r.hit_factor is not None
                   and _norm(r.division) == _norm(row.division)), reverse=True)


def apply_row(sh, row: PublicRow):
    """Time, points, division and power factor into a stage's Shooter.

    Not the club. It is cut off mid-word by the results cell often enough to be untrustworthy,
    and the field in the stage setup is typed by the person whose club it is - so that field
    wins, and a fetch never writes over it.

    No hits: see the module docstring for where they are and why this route cannot have them.
    """
    if row.points is not None:
        sh.score = row.points
    if row.time is not None:
        sh.official_time = row.time
    if row.division:
        sh.discipline = row.division
    if row.power_factor:
        sh.power_factor = row.power_factor


def apply_placings(sh, rows: List[PublicRow], row: PublicRow) -> None:
    """Where they came on this stage, for the placing box on the overlay."""
    d, d_of, c, c_of = placings(rows, row)
    sh.stage_place, sh.stage_place_of = int(d), int(d_of)
    sh.combined_place, sh.combined_place_of = int(c), int(c_of)
    sh.stage_best_hf = best_hit_factor(rows, row)
    sh.stage_field = field_hit_factors(rows, row)
