"""Shoot'n Score It (shootnscoreit.com) results import, via its GraphQL API.

Every request carries your personal API key (`x-api-key`, from your SSI account settings) and a
short-lived login token (`Authorization: JWT …`). The login uses your SSI email and password
once; after that only the refresh token is kept, in the system keyring. Without a keyring neither
it nor the API key is written anywhere: they last until the app closes. The password itself is
never stored.

Request shapes follow SSI's public GraphQL schema as used by working open-source clients:
  match:   event(content_type, id)  – stages + competitors        (IPSC matches: content_type 22)
  scores:  stage(content_type: 24, id) { scorecards }             – one stage at a time
SSI asks API users to keep the load low, so the app sends one request at a time, caches what
it fetched, and backs off after errors.
"""
from __future__ import annotations

import json
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from .i18n import tr as _tr

GRAPHQL_URL = "https://shootnscoreit.com/graphql/"
STAGE_CT = 24
TIMEOUT = 25.0
USER_AGENT = "IPSC-Shot-Analyzer (desktop; one request at a time)"
MATCH_URL_RE = re.compile(r"shootnscoreit\.com/event/(\d+)/(\d+)", re.I)


class SSIError(Exception):
    """Anything that went wrong talking to SSI, with a message fit for the user."""


class SSILoginNeeded(SSIError):
    """No valid login: ask for the SSI password (once) and call SSIClient.login()."""


# ---------------------------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------------------------
@dataclass
class Stage:
    id: str
    number: int
    name: str
    max_points: int = 0
    minimum_rounds: int = 0


@dataclass
class Competitor:
    id: str
    first_name: str
    last_name: str
    number: str = ""
    club: str = ""
    division: str = ""
    major: bool = False
    category: str = ""

    @property
    def label(self) -> str:
        bits = [f"{self.first_name} {self.last_name}".strip()]
        if self.number:
            bits.insert(0, f"#{self.number}")
        if self.division:
            bits.append(self.division)
        if self.club:
            bits.append(self.club)
        return " · ".join(bits)


@dataclass
class Match:
    ct: int
    id: str
    name: str
    starts: str = ""
    stages: List[Stage] = field(default_factory=list)
    competitors: List[Competitor] = field(default_factory=list)


@dataclass
class Scorecard:
    competitor_id: str
    a: int = 0
    c: int = 0
    d: int = 0
    miss: int = 0
    no_shoot: int = 0
    procedural: int = 0
    points: Optional[float] = None
    hit_factor: Optional[float] = None
    time: Optional[float] = None
    dq: bool = False
    dnf: bool = False


def parse_match_url(url: str) -> Tuple[int, str]:
    """'https://shootnscoreit.com/event/22/26547/' -> (22, '26547')."""
    m = MATCH_URL_RE.search(url or "")
    if not m:
        raise SSIError(_tr("That doesn't look like a Shoot'n Score It match link.\n"
                       "It should look like https://shootnscoreit.com/event/22/12345/"))
    return int(m.group(1)), m.group(2)


def _num(v) -> Optional[float]:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _int(v) -> int:
    x = _num(v)
    return int(round(x)) if x is not None else 0


# ---------------------------------------------------------------------------------------------
# credentials: API key and refresh token in the keyring, or nowhere; the email in a settings file
# ---------------------------------------------------------------------------------------------
class Credentials:
    SERVICE = "IPSC Shot Analyzer – Shoot'n Score It"

    def __init__(self, path):
        from pathlib import Path
        self.path = Path(path)
        self.api_key = ""
        self.email = ""
        self.refresh_token = ""
        self.refresh_expires = ""
        self.last_match_url = ""
        self.last_competitor: Dict[str, str] = {}     # match url -> competitor id
        self._load()

    # Without a keyring, what was entered lasts until the app closes: {file: (API key, email, login)}
    _session: Dict[str, Tuple[str, str, str]] = {}

    @staticmethod
    def _keyring():
        try:
            import keyring  # Windows Credential Manager / macOS Keychain / Secret Service
            ring = keyring.get_keyring()
            if "plaintext" in type(ring).__name__.lower():
                return None                     # a "keyring" that is only a readable file
            return keyring
        except Exception:  # noqa: BLE001
            return None

    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.email = d.get("email", "")
        self.refresh_expires = d.get("refresh_expires", "")
        self.last_match_url = d.get("last_match_url", "")
        self.last_competitor = dict(d.get("last_competitor", {}))
        key = tok = ""
        kr = self._keyring()
        if kr is not None:
            try:
                key = kr.get_password(self.SERVICE, "api-key") or ""
                tok = (kr.get_password(self.SERVICE, self.email) or "") if self.email else ""
            except Exception:  # noqa: BLE001
                pass
        s_key, s_mail, s_tok = self._session.get(str(self.path), ("", "", ""))
        # Up to 1.40.2 both ended up readable in this file when there was no keyring.
        self.api_key = key or s_key or d.get("api_key", "")
        self.refresh_token = tok or (s_tok if s_mail == self.email else "") or d.get("refresh_token", "")
        if "api_key" in d or "refresh_token" in d:
            try:
                self.save()                     # into the keyring if there is one now, and out of the file
            except OSError:
                pass

    def _keep(self, kr, user: str, secret: str) -> bool:
        """Put a secret in the keyring, or take it out if it is empty. True if that worked."""
        try:
            if secret:
                kr.set_password(self.SERVICE, user, secret)
                return kr.get_password(self.SERVICE, user) == secret
            if kr.get_password(self.SERVICE, user):
                kr.delete_password(self.SERVICE, user)
            return True
        except Exception:  # noqa: BLE001
            return False

    def save(self):
        kr = self._keyring()
        kept = kr is not None and self._keep(kr, "api-key", self.api_key)
        if kr is not None and self.email:
            kept = self._keep(kr, self.email, self.refresh_token) and kept
        self._session.pop(str(self.path), None)
        if not kept:
            self._session[str(self.path)] = (self.api_key, self.email, self.refresh_token)
        d = {"email": self.email, "refresh_expires": self.refresh_expires,
             "last_match_url": self.last_match_url, "last_competitor": self.last_competitor}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    @classmethod
    def remembers(cls) -> bool:
        """Whether this computer has somewhere safe to keep the API key and the login."""
        kr = cls._keyring()
        if kr is None:
            return False
        try:
            kr.get_password(cls.SERVICE, "api-key")
            return True
        except Exception:  # noqa: BLE001
            return False

    def forget_login(self):
        self.refresh_token, self.refresh_expires = "", ""
        self.save()

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.email)


# ---------------------------------------------------------------------------------------------
# client
# ---------------------------------------------------------------------------------------------
MATCH_QUERY = """
query GetMatch($ct: Int!, $id: String!) {
  event(content_type: $ct, id: $id) {
    id
    name
    starts
    ... on IpscMatchNode {
      stages {
        id
        number
        name
        ... on IpscStageNode { max_points minimum_rounds }
      }
      competitors_approved_w_wo_results_not_dnf {
        id
        ... on IpscCompetitorNode {
          first_name last_name number club category
          get_division_display get_handgun_div_display handgun_div shoots_handgun_major
        }
      }
    }
  }
}"""

STAGE_QUERY = """
query GetStageScorecards($ct: Int!, $id: String!) {
  stage(content_type: $ct, id: $id) {
    id
    number
    name
    ... on IpscStageNode {
      scorecards {
        ... on IpscScoreCardNode {
          points hitfactor time disqualified stage_not_fired
          ascore bscore cscore dscore miss penalty procedural
          competitor { id }
        }
      }
    }
  }
}"""

LOGIN_MUTATION = ("mutation Login($email: String!, $pwd: String!) { token_auth(email: $email, password: $pwd) "
                  "{ success errors token { token } refresh_token { token expires_at } } }")
REFRESH_MUTATION = ("mutation Refresh($rt: String!) { refresh_token(refresh_token: $rt, "
                    "revoke_refresh_token: false) { success errors token { token } "
                    "refresh_token { token expires_at } } }")

_EXPIRED = re.compile(r"expired|signature|jwt|not authenticated|authenticat", re.I)


class SSIClient:
    """One request at a time (SSI asks for low concurrency); results cached for this session."""

    _lock = threading.Lock()
    _backoff_until = 0.0

    def __init__(self, creds: Credentials, url: str = GRAPHQL_URL):
        self.creds = creds
        self.url = url
        self.jwt = ""
        self._cache: Dict[tuple, object] = {}

    # -- transport ---------------------------------------------------------------------------
    def _post(self, query: str, variables: dict, auth: bool) -> dict:
        if not self.creds.api_key:
            raise SSIError(_tr("Add your Shoot'n Score It API key first (Account settings on shootnscoreit.com)."))
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "x-api-key": self.creds.api_key, "User-Agent": USER_AGENT}
        if auth:
            headers["Authorization"] = f"JWT {self.jwt}"
        body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
        with SSIClient._lock:                      # never more than one request in flight
            wait = SSIClient._backoff_until - time.monotonic()
            if wait > 0:
                raise SSIError(_tr("Shoot'n Score It asked us to slow down – try again in {0} s.", int(wait) + 1))
            req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT, context=ssl.create_default_context()) as r:
                    raw = r.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 502, 503, 504):
                    retry = e.headers.get("Retry-After") if e.headers else None
                    secs = float(retry) if retry and str(retry).isdigit() else 60.0
                    SSIClient._backoff_until = time.monotonic() + secs
                    raise SSIError(_tr("Shoot'n Score It is busy (HTTP {0}). Try again in a minute.", e.code)) from e
                if e.code in (401, 403):
                    raise SSIError(_tr("Shoot'n Score It refused the request (HTTP {0}). Check your API key "
                                       "in the SSI settings.", e.code)) from e
                raise SSIError(_tr("Shoot'n Score It answered HTTP {0}.", e.code)) from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                raise SSIError(_tr("Couldn't reach shootnscoreit.com ({0}). Check your internet connection.",
                                   getattr(e, 'reason', e))) from e
        try:
            d = json.loads(raw.decode("utf-8"))
        except ValueError as e:
            raise SSIError(_tr("Shoot'n Score It sent an unexpected answer.")) from e
        return d

    @staticmethod
    def _errors(d: dict) -> str:
        return "; ".join(str(e.get("message", e)) for e in (d.get("errors") or []))

    # -- login -------------------------------------------------------------------------------
    def _take_tokens(self, node: dict):
        self.jwt = node["token"]["token"]
        self.creds.refresh_token = node["refresh_token"]["token"]
        self.creds.refresh_expires = node["refresh_token"].get("expires_at", "")
        self.creds.save()

    def login(self, password: str):
        """Log in with the SSI password (used once, never stored)."""
        if not self.creds.email:
            raise SSIError(_tr("Enter the email address of your Shoot'n Score It account."))
        d = self._post(LOGIN_MUTATION, {"email": self.creds.email, "pwd": password}, auth=False)
        if d.get("errors"):
            raise SSIError(self._nice(self._errors(d)))
        ta = (d.get("data") or {}).get("token_auth") or {}
        if not ta.get("success") or not (ta.get("token") or {}).get("token"):
            raise SSIError(_tr("Shoot'n Score It didn't accept that email and password."))
        self._take_tokens(ta)

    def _refresh(self) -> bool:
        if not self.creds.refresh_token:
            return False
        d = self._post(REFRESH_MUTATION, {"rt": self.creds.refresh_token}, auth=False)
        r = (d.get("data") or {}).get("refresh_token") or {}
        if d.get("errors") or not r.get("success") or not (r.get("token") or {}).get("token"):
            self.creds.forget_login()
            return False
        self._take_tokens(r)
        return True

    def _ensure_login(self):
        if self.jwt:
            return
        if not self._refresh():
            raise SSILoginNeeded(_tr("Log in to Shoot'n Score It (once) to fetch results."))

    @staticmethod
    def _nice(msg: str) -> str:
        if re.search(r"invalid api key", msg, re.I):
            return (_tr("Shoot'n Score It says the API key is invalid. Check it in your SSI account settings "
                    "(some keys are only enabled at certain times)."))
        return _tr("Shoot'n Score It: {0}", msg)

    def query(self, q: str, variables: dict) -> dict:
        self._ensure_login()
        d = self._post(q, variables, auth=True)
        if d.get("errors") and _EXPIRED.search(self._errors(d)) and not re.search(r"api key", self._errors(d), re.I):
            self.jwt = ""                       # token expired: refresh once and retry
            if not self._refresh():
                raise SSILoginNeeded(_tr("Your Shoot'n Score It login has expired – log in again."))
            d = self._post(q, variables, auth=True)
        if d.get("errors") and not d.get("data"):
            raise SSIError(self._nice(self._errors(d)))
        return d.get("data") or {}

    # -- results -----------------------------------------------------------------------------
    def match(self, url: str) -> Match:
        ct, mid = parse_match_url(url)
        key = ("match", ct, mid)
        if key in self._cache:
            return self._cache[key]
        ev = self.query(MATCH_QUERY, {"ct": ct, "id": mid}).get("event")
        if not ev:
            raise SSIError(_tr("Shoot'n Score It has no match at that link (or it isn't visible to your account)."))
        stages = [Stage(id=str(s["id"]), number=_int(s.get("number")), name=s.get("name") or "",
                        max_points=_int(s.get("max_points")), minimum_rounds=_int(s.get("minimum_rounds")))
                  for s in ev.get("stages") or []]
        comps = []
        for c in ev.get("competitors_approved_w_wo_results_not_dnf") or []:
            comps.append(Competitor(
                id=str(c["id"]), first_name=c.get("first_name") or "", last_name=c.get("last_name") or "",
                number=str(c.get("number") or ""), club=c.get("club") or "",
                division=c.get("get_division_display") or c.get("get_handgun_div_display") or c.get("handgun_div") or "",
                major=bool(c.get("shoots_handgun_major")), category=c.get("category") or ""))
        if not stages and not comps:
            raise SSIError(_tr("Only IPSC-style matches can be imported so far (this match has no IPSC stages)."))
        m = Match(ct=ct, id=mid, name=ev.get("name") or "", starts=ev.get("starts") or "",
                  stages=sorted(stages, key=lambda s: s.number),
                  competitors=sorted(comps, key=lambda c: (c.last_name.casefold(), c.first_name.casefold())))
        self._cache[key] = m
        return m

    def scorecards(self, stage_id: str) -> Dict[str, Scorecard]:
        key = ("stage", stage_id)
        if key in self._cache:
            return self._cache[key]
        st = self.query(STAGE_QUERY, {"ct": STAGE_CT, "id": str(stage_id)}).get("stage") or {}
        out: Dict[str, Scorecard] = {}
        for sc in st.get("scorecards") or []:
            comp = (sc.get("competitor") or {}).get("id")
            if comp is None:
                continue
            out[str(comp)] = Scorecard(
                competitor_id=str(comp), a=_int(sc.get("ascore")),
                c=_int(sc.get("bscore")) + _int(sc.get("cscore")), d=_int(sc.get("dscore")),
                miss=_int(sc.get("miss")), no_shoot=_int(sc.get("penalty")), procedural=_int(sc.get("procedural")),
                points=_num(sc.get("points")), hit_factor=_num(sc.get("hitfactor")), time=_num(sc.get("time")),
                dq=bool(sc.get("disqualified")), dnf=bool(sc.get("stage_not_fired")))
        self._cache[key] = out
        return out


def apply_scorecard(sh, comp: Optional[Competitor], card: Scorecard):
    """Fill a stage's Shooter from SSI. Name/club/division only if given (comp)."""
    if comp is not None:
        sh.first_name, sh.last_name = comp.first_name, comp.last_name
        sh.display_name = sh.auto_display_name()
        if comp.division:
            sh.discipline = comp.division
        sh.power_factor = "Major" if comp.major else "Minor"
    sh.alpha, sh.charlie, sh.delta = card.a, card.c, card.d
    sh.mike, sh.no_shoot, sh.procedurals = card.miss, card.no_shoot, card.procedural
    if card.points is not None:
        sh.score = card.points
    if card.time is not None:
        sh.official_time = card.time
    sh.dq = card.dq


def fetched_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
