"""Can the app get match details from here? Does what "Fetch results" does, and says how far it got.

A page that answers isn't proof enough: a hotel network answers everything with its own sign-in page. So a match is really
read. At most five pages are asked for, and only when the user asks for the check.
"""
from __future__ import annotations

import socket
import ssl
import urllib.error
from dataclasses import dataclass
from typing import List, Optional

from . import blocked, ssi_public, updates
from .i18n import tr as _tr

KNOWN = "https://shootnscoreit.com/event/22/26547/"       # an old match with public results, to try when there is no other


@dataclass
class Step:
    name: str
    ok: Optional[bool]          # None: never got that far
    say: str = ""
    word: str = ""              # instead of "Doesn't work"


@dataclass
class Answer:
    steps: List[Step]
    ok: bool                    # match details can be fetched
    say: str
    detail: str = ""            # for the log and a bug report


def _root(e: BaseException) -> BaseException:
    """What really went wrong, under our own message."""
    while True:
        under = e.__cause__ or (e.reason if isinstance(getattr(e, "reason", None), BaseException) else None)
        if under is None:
            return e
        e = under


def _why(e: BaseException) -> str:
    r = _root(e)
    if isinstance(r, ssl.SSLCertVerificationError):
        return _tr("The secure connection wasn't trusted. Check the computer's date and time. An antivirus program or a work "
                   "network can also be the reason.")
    if isinstance(r, socket.gaierror):
        return _tr("The address couldn't be found.")
    if isinstance(r, TimeoutError):
        return _tr("No answer in time.")
    if isinstance(r, ConnectionError):
        return _tr("The connection was refused or broken off.")
    return str(e if isinstance(e, ssi_public.SSIError) else r) or type(r).__name__


def _answered(e: BaseException) -> bool:
    """SSI was reached, whatever it said."""
    return not isinstance(e.__cause__, OSError) or isinstance(e.__cause__, urllib.error.HTTPError)


def _read(client, url: str):
    """The match, and how many shooters the first result page has."""
    m = client.match(url)
    for s in m.stages:
        page = s.combined_url or next((u for _, u in s.result_urls), "")
        if page:
            return m, s, len(ssi_public.parse_stage_table(client._get(page)))
    raise ssi_public.SSIError(_tr("No public stage results for this match (yet)."))


def _online() -> Optional[Exception]:
    """None when something else on the internet answers."""
    try:
        updates._get(updates.BY_NAME, updates.TIMEOUT)
    except urllib.error.HTTPError:
        pass
    except Exception as e:  # noqa: BLE001 - whatever it is, it didn't answer
        return e
    return None


def _local(wrong, off, look: blocked.Look):
    """(what stops this very app or None, what to say when nothing does)."""
    allow = _tr("Allow this file in the firewall or antivirus program:\n{0}", blocked.program())
    if look.rule is not None:
        rule = (_tr("Windows Firewall has a rule that blocks the app: “{0}”.", look.rule) if look.rule else
                _tr("Windows Firewall has a rule that blocks the app."))
        return rule + " " + _tr("It is under Outbound Rules in “Windows Defender Firewall with Advanced Security”. Turn it off "
                                "there, or ask whoever looks after the computer.") + "\n" + blocked.program(), ""
    refused = getattr(_root(wrong), "winerror", None) == blocked.REFUSED
    if look.only_allowed and (refused or look.others):
        return _tr("Windows Firewall only lets out programs that have been allowed.") + " " + allow, ""
    if look.others:
        return _tr("Another program on this computer gets through, but not this app.") + " " + allow, ""
    if refused:
        return _tr("Windows refused the app the connection, which is what a firewall does.") + " " + allow, ""
    if look.script:
        return None, _tr("The network uses an automatic proxy script, which the app can't follow.")
    if look.others is False:
        return None, _tr("Other programs on this computer don't get through either.")
    return None, _tr("Nothing found that blocks it.")


def check(url: str = "", client=None, online=_online, look=blocked.look) -> Answer:
    """Try it for real. url: the user's own match, if any."""
    url = (url or "").strip()
    if url:
        ssi_public.parse_match_url(url)                 # not a match link: SSIError, before anything is asked
    client = client or ssi_public.PublicClient()
    names = (_tr("Internet"), _tr("Shoot'n Score It"), _tr("Match details"), _tr("This app"))
    through = Step(names[3], True, _tr("Isn't blocked by a firewall"))
    wrong = other = None
    try:
        m, s, n = _read(client, url or KNOWN)
    except Exception as e:  # noqa: BLE001 - shown to the user
        wrong = e
        if url and _answered(e):                        # is it this match, or all of them?
            try:
                m, s, n = _read(client, KNOWN)
                other = e
            except Exception as e2:  # noqa: BLE001
                wrong = e2
    if wrong is None or other is not None:
        found = _tr("Read “{0}”: {1} stages, and {2} results on stage {3}.", m.name, len(m.stages), n, s.number)
        steps = [Step(names[0], True, _tr("Connected")), through, Step(names[1], True, _tr("Answers")),
                 Step(names[2], True, found)]
        if other is None:
            return Answer(steps, True, _tr("Everything works. The app can get match details."))
        steps.append(Step(_tr("Your match"), False, str(other)))
        return Answer(steps, True, _tr("The connection works, but this match can't be read."), repr(other))
    detail = f"{wrong!r} <- {_root(wrong)!r}"
    if _answered(wrong):
        return Answer([Step(names[0], True, _tr("Connected")), through, Step(names[1], True, _tr("Answers")),
                       Step(names[2], False, str(wrong))], False,
                      _tr("Shoot'n Score It answers, but the match details can't be read. Try again in a while. On a network "
                          "where you have to sign in, open a web page in your browser first."), detail)
    off = online()
    trust = isinstance(_root(wrong), ssl.SSLCertVerificationError)      # let through, but not to who it should be
    seen = blocked.Look() if trust else look(f"{ssi_public.BASE}/ipsc/results/match/{ssi_public.parse_match_url(KNOWN)[1]}/selection/")
    stopped, else_ = _local(wrong, off, seen)
    detail += f"; GitHub: {off!r}; {seen}"
    if stopped:
        net = Step(names[0], True, _tr("Connected")) if seen.others or off is None else Step(names[0], None)
        return Answer([net, Step(names[3], False, stopped, _tr("Blocked")), Step(names[1], None), Step(names[2], None)], False,
                      _tr("Something on this computer stops the app from reaching Shoot'n Score It."), detail)
    app = Step(names[3], None, "" if trust else else_)
    if off is not None:
        return Answer([Step(names[0], False, _why(off)), app, Step(names[1], False, _why(wrong)), Step(names[2], None)], False,
                      _tr("The app can't reach the internet. Check the connection."), detail)
    return Answer([Step(names[0], True, _tr("Connected")), app, Step(names[1], False, _why(wrong)), Step(names[2], None)], False,
                  _tr("The internet works, but Shoot'n Score It can't be reached. Try opening shootnscoreit.com in your browser. "
                      "If it opens there, something on this computer or network blocks the app."), detail)
