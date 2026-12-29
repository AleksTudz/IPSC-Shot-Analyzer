"""The API key and login that older versions kept are cleared away, once, and nothing else is."""
import json
import os
import sys
import tempfile
import types
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
store, asked = {}, []
kr = types.ModuleType("keyring")
trouble = {"now": None}


def get(s, u):
    asked.append(u)
    if trouble["now"]:
        raise trouble["now"]
    return store.get((s, u))


kr.get_password, kr.delete_password = get, lambda s, u: store.pop((s, u))
sys.modules["keyring"] = kr
from ipsc.ssi_forget import SERVICE, forget  # noqa: E402

f = Path(tempfile.mkdtemp()) / "shootnscoreit.json"
MAIL, LAST = "me@example.com", {"last_match_url": "u", "last_competitor": {"public:u": ["A", "B"]}}


def old(**more):
    f.write_text(json.dumps({"email": MAIL, "refresh_expires": "2027", **LAST, **more}))
    store.update({(SERVICE, "api-key"): "KEY", (SERVICE, MAIL): "TOKEN", ("other", MAIL): "theirs"})


assert not forget(f) and not asked, "never used: nothing is touched"
old()
assert forget(f) and store == {("other", MAIL): "theirs"} and json.loads(f.read_text()) == LAST
asked.clear()
assert not forget(f) and not asked, "done once"
old(api_key="KEY", refresh_token="TOKEN")
assert forget(f) and "KEY" not in f.read_text() and "TOKEN" not in f.read_text()


class NoKeyringError(RuntimeError):
    pass


trouble["now"] = NoKeyringError()
old()
assert forget(f) and MAIL not in f.read_text(), "a computer without a keyring has nothing kept"
trouble["now"] = RuntimeError("locked")
old(api_key="KEY")
assert not forget(f) and "KEY" not in f.read_text() and json.loads(f.read_text())["email"] == MAIL
trouble["now"] = None
assert forget(f) and (SERVICE, "api-key") not in store, "tried again at the next start"
f.write_text("{broken")
assert not forget(f)

# and nothing in the app asks for a key, or can use one
for p in [*(root / "ipsc").rglob("*.py"), root / "app.py"]:
    s = p.read_text(encoding="utf-8")
    assert "graphql" not in s and "x-api-key" not in s and "token_auth" not in s, p.name
print("OK")
