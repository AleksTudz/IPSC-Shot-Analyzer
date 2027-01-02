"""Is it this app that isn't let through, or the whole computer?

Windows lets every program out unless somebody has said otherwise: a rule in Windows Firewall, an antivirus program or a
firewall of another make. What is asked here only reads; no rule is ever made or changed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Iterable, Optional

from . import applog

RULES = (r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules",
         r"SOFTWARE\Policies\Microsoft\WindowsFirewall\FirewallRules")
PROFILES = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
SCRIPT = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
REFUSED = 10013                         # WSAEACCES: Windows itself said no, which is what its firewall does


@dataclass
class Look:
    rule: Optional[str] = None          # a Windows Firewall rule that blocks this app: its name, maybe ""
    only_allowed: bool = False          # Windows Firewall lets out nothing but what has been allowed
    others: Optional[bool] = None       # another program gets through to the same place. None: couldn't be tried
    script: bool = False                # the network has an automatic proxy script, which the app can't follow


def program() -> str:
    """The file a firewall knows this app by."""
    return os.environ.get("APPIMAGE") or os.path.realpath(sys.executable)


def blocking(rules: Iterable[str], exe: str) -> Optional[str]:
    """The name of a rule that keeps this program from web pages, as Windows stores rules."""
    same = lambda p: os.path.normcase(os.path.expandvars(p)) == os.path.normcase(exe)  # noqa: E731
    for raw in rules:
        d, ports = {}, []
        for part in str(raw).split("|"):
            k, eq, v = part.partition("=")
            if eq and k.startswith("RPort"):
                ports.append(v)
            elif eq:
                d.setdefault(k, v)
        if (d.get("Action"), d.get("Dir"), d.get("Active", "").upper()) != ("Block", "Out", "TRUE") or not same(d.get("App", "")):
            continue
        if d.get("Protocol", "6") not in ("6", "256") or (ports and "443" not in ports):
            continue
        name = d.get("Name", "")
        return "" if name.startswith("@") else name
    return None


def _windows(look: Look, exe: str) -> None:
    import winreg as r
    found = []
    for path in RULES:
        try:
            with r.OpenKey(r.HKEY_LOCAL_MACHINE, path) as k:
                found += [r.EnumValue(k, i)[1] for i in range(r.QueryInfoKey(k)[1])]
        except OSError:
            pass
    look.rule = blocking(found, exe)

    def value(root, path, name):
        try:
            with r.OpenKey(root, path) as k:
                return r.QueryValueEx(k, name)[0]
        except OSError:
            return None
    for p in ("DomainProfile", "StandardProfile", "PublicProfile"):
        at = PROFILES + "\\" + p
        if value(r.HKEY_LOCAL_MACHINE, at, "EnableFirewall") == 1 and value(r.HKEY_LOCAL_MACHINE, at, "DefaultOutboundAction") == 1:
            look.only_allowed = True
    look.script = bool(value(r.HKEY_CURRENT_USER, SCRIPT, "AutoConfigURL"))


def others(url: str, seconds: float = 12.0) -> Optional[bool]:
    """Whether curl, which comes with Windows and macOS, gets an answer there. Only asks, and fetches nothing."""
    win = sys.platform.startswith("win")
    curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe") if win else shutil.which("curl")
    if not curl or not os.path.exists(curl):
        return None
    env = dict(os.environ)
    if "LD_LIBRARY_PATH_ORIG" in env:                   # the packaged app's own libraries aren't for curl
        env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    elif getattr(sys, "frozen", False):
        env.pop("LD_LIBRARY_PATH", None)
    try:
        p = subprocess.run([curl, "-sS", "-I", "-o", os.devnull, "-m", str(int(seconds)), "-A", "IPSC-Shot-Analyzer", url],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds + 5, env=env,
                           **({"creationflags": 0x08000000} if win else {}))
    except (OSError, subprocess.SubprocessError):
        applog.quiet("another program couldn't be tried against the site")
        return None
    return p.returncode == 0


def look(url: str) -> Look:
    got = Look()
    if sys.platform.startswith("win"):
        try:
            _windows(got, program())
        except Exception:  # noqa: BLE001 - only a help in finding out why
            applog.quiet("the firewall's rules couldn't be read")
    got.others = others(url)
    return got
