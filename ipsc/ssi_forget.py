"""Clears away the Shoot'n Score It API key and login that versions up to 1.50 could keep on this computer.

The app has no use for them any more, so they shouldn't be left lying around. It is done once: the file is then
written without an email, and that is how it can be told. The keyring package is only here for this.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import applog

SERVICE = "IPSC Shot Analyzer – Shoot'n Score It"


def forget(path) -> bool:
    """True when something was cleared away. When the keyring can't be reached it is tried again at the next start."""
    path = Path(path)
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(d, dict) or not {"email", "api_key", "refresh_token"} & set(d):
        return False
    left = False
    try:
        import keyring
        for user in ("api-key", d.get("email")):
            if user and keyring.get_password(SERVICE, user):
                keyring.delete_password(SERVICE, user)
                left = left or bool(keyring.get_password(SERVICE, user))
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001 - no keyring on this computer is fine, a locked one is not
        applog.quiet("the old login couldn't be cleared from the key store")
        left = type(e).__name__ != "NoKeyringError"
    kept = {k: d[k] for k in ("last_match_url", "last_competitor") if k in d}
    if left:
        kept["email"] = d.get("email", "")
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(kept, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        applog.quiet("the old login couldn't be cleared")
        return False
    return not left
