"""Autosave: it must never lose work, and never corrupt a file it is writing."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipsc import autosave as A

tmp = tempfile.mkdtemp(prefix="ipsc-autosave-")
A.recovery_dir = lambda _d=os.path.join(tmp, "recovery"): (os.makedirs(_d, exist_ok=True) or __import__("pathlib").Path(_d))
for r in A.list_recoveries():
    A.clear_recovery(r.path)

# --- atomic write ---------------------------------------------------------
p = os.path.join(tmp, "s.json")
A.atomic_write(p, '{"a": 1}')
assert open(p).read() == '{"a": 1}'
A.atomic_write(p, '{"a": 2}')
assert open(p).read() == '{"a": 2}', "a second write replaces the first cleanly"
assert not [f for f in os.listdir(tmp) if f.endswith(".tmp")], "no temp files left behind"

# --- a clock we control, so the test is not timing-dependent --------------
now = [1000.0]
body = ['{"stage": "one"}']
s = A.AutoSaver(lambda: body[0], key="match1-stage1", interval=45.0, clock=lambda: now[0])

# nothing to do until something changes
assert not s.due() and not s.tick(), "a document nobody touched must not be written"
s.touch()
assert s.dirty and not s.due(), "dirty, but not yet time"
now[0] += 50
assert s.due(), "dirty and the interval has passed"

# --- with no file yet, work goes to a recovery copy -----------------------
assert s.tick() is True
assert not s.dirty, "writing clears the flag"
recs = A.list_recoveries()
assert len(recs) == 1, f"expected one recovery copy, got {len(recs)}"
assert recs[0].text() == '{"stage": "one"}', "the recovery copy holds the work"
assert recs[0].origin == "" and recs[0].when > 0
assert "recovery copy" in s.status()

# --- once it has a name, it writes there and the recovery copy goes -------
real = os.path.join(tmp, "stage1.json")
A.atomic_write(real, '{"stage": "as opened"}')
s.set_path(real)
assert A.list_recoveries() == [], "a document with a home needs no recovery copy"
body[0] = '{"stage": "edited"}'
s.touch()
now[0] += 50
assert s.tick() is True
assert open(real).read() == '{"stage": "edited"}', "autosave writes to the real file"

# --- and keeps one way back -----------------------------------------------
bak = s.revert_path()
assert bak and open(bak).read() == '{"stage": "as opened"}', "the file as opened is kept once"
body[0] = '{"stage": "edited again"}'
s.touch(); now[0] += 50; s.tick()
assert open(bak).read() == '{"stage": "as opened"}', "the backup is the opened state, not the last autosave"

# --- switched off, it does nothing ----------------------------------------
off = A.AutoSaver(lambda: "x", key="off", interval=1.0, enabled=False, clock=lambda: now[0])
off.touch(); now[0] += 10
assert not off.due() and off.tick() is False
assert off.save_now() is False, "and an ordinary save request is declined"
assert off.save_now("force") is True, "but closing the window can still force one"
assert "Autosave off" in A.AutoSaver(lambda: "x", enabled=False).status()

# --- a broken document must not stop the timer ----------------------------
def boom():
    raise ValueError("nope")
b = A.AutoSaver(boom, key="broken", interval=0.0, clock=lambda: now[0])
b.touch()
assert b.save_now() is False and "nope" in b.last_error, "it reports instead of raising"
assert "Autosave failed" in b.status()

# an unwritable target is reported, not raised
u = A.AutoSaver(lambda: "x", key="unwritable", interval=0.0, clock=lambda: now[0])
u.set_path(os.path.join(tmp, "no-such-dir", "x.json"))
u.touch()
assert u.save_now() is False and u.last_error, "a bad path is reported"

# --- recovery listing survives junk in the folder -------------------------
for r in A.list_recoveries():      # the forced save above left one; start this part clean
    A.clear_recovery(r.path)
A.write_recovery("k1", "Stage 1", "", '{"a":1}')
with open(os.path.join(str(A.recovery_dir()), "garbage.json"), "w") as f:
    f.write("not json at all")
got = A.list_recoveries()
assert len(got) == 1 and got[0].name == "Stage 1", "unreadable files are skipped, not fatal"
A.clear_recovery("k1")
assert A.list_recoveries() == []
A.clear_recovery("k1")      # clearing twice must not raise
print("OK")
