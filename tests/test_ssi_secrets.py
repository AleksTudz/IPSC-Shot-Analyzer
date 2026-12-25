"""The API key and the login are in the keyring or nowhere: never readable in a file."""
import json, os, sys, tempfile, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path

store = {}


class Ring:
    pass


class PlaintextKeyring:
    pass


class Fails:
    pass


kr = types.ModuleType("keyring")
now = {"ring": Ring()}


def guard(f):
    def g(*a):
        if isinstance(now["ring"], Fails):
            raise RuntimeError("no recommended backend")
        return f(*a)
    return g


kr.get_keyring = lambda: now["ring"]
kr.get_password = guard(lambda s, u: store.get((s, u)))
kr.set_password = guard(lambda s, u, p: store.__setitem__((s, u), p))
kr.delete_password = guard(lambda s, u: store.pop((s, u)))
sys.modules["keyring"] = kr
from ipsc.ssi import Credentials  # noqa: E402

KEY, TOK, MAIL = "key-abc", "token-xyz", "me@example.com"
d = Path(tempfile.mkdtemp())


def on_disk():
    return "".join(p.read_text(encoding="utf-8") for p in d.iterdir())


def restart():
    Credentials._session.clear()


for ring in (Fails(), PlaintextKeyring()):
    now["ring"] = ring
    f = d / "a.json"
    c = Credentials(f)
    c.api_key, c.email, c.refresh_token = KEY, MAIL, TOK
    c.save()
    assert KEY not in on_disk() and TOK not in on_disk(), on_disk()
    assert not store and not Credentials.remembers()
    again = Credentials(f)                      # another window, the same session
    assert (again.api_key, again.refresh_token) == (KEY, TOK), "asked twice in one session"
    restart()
    later = Credentials(f)
    assert (later.api_key, later.refresh_token, later.email) == ("", "", MAIL)

    # A file from 1.40.2: still works this once, and the secrets are gone from it.
    f.write_text(json.dumps({"email": MAIL, "api_key": KEY, "refresh_token": TOK, "last_match_url": "u"}))
    c = Credentials(f)
    assert (c.api_key, c.refresh_token, c.last_match_url) == (KEY, TOK, "u")
    assert KEY not in on_disk() and TOK not in on_disk(), "left behind in the file"
    restart()

# The same file on a computer that has a keyring now: moved there.
now["ring"] = Ring()
f.write_text(json.dumps({"email": MAIL, "api_key": KEY, "refresh_token": TOK}))
c = Credentials(f)
assert KEY not in on_disk() and TOK not in on_disk() and Credentials.remembers()
restart()
c = Credentials(f)
assert (c.api_key, c.refresh_token) == (KEY, TOK), "the keyring lost them"

# Cleared means cleared.
c.api_key = ""
c.forget_login()
assert not store, store
restart()
assert not Credentials(f).api_key
print("in the keyring or nowhere")
