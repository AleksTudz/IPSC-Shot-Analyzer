"""What the tracker remembers about a shooter between stages."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
import numpy as np
from ipsc.models import Shooter
from ipsc.track_memory import TrackMemory

tmp = Path(tempfile.mkdtemp(prefix="ipsc-mem-")) / "mem.json"
m = TrackMemory(tmp)
a, b = Shooter("Aleks", "Tudzarovski"), Shooter("Jens", "Eriksson")

# --- a shooter nobody has seen -------------------------------------------
assert m.profile(a) is None and m.hist(a) is None and m.height(a) == 0.0

# --- after a stage, they are known ---------------------------------------
h1 = np.zeros(864, dtype=np.float32)
h1[100] = 3.0
h1[200] = 1.0
m.remember(a, h1, 0.08, [6, 12, 12])
got = m.hist(a)
assert got is not None and abs(float(got.sum()) - 1.0) < 1e-5, "the histogram comes back normalised"
assert got[100] > got[200], "and keeps its shape"
assert abs(m.height(a) - 0.08) < 1e-6
assert m.hist(b) is None, "and says nothing about anyone else"

# --- a second stage is averaged in, not thrown away ----------------------
h2 = np.zeros(864, dtype=np.float32)
h2[200] = 4.0
m.remember(a, h2, 0.10, [6, 12, 12])
mix = m.hist(a)
assert mix[100] > 0 and mix[200] > 0, "both stages are in there"
assert m.profile(a)["seen"] == 2
assert 0.08 < m.height(a) < 0.10, "the height is a running mean too"

# --- one odd stage does not become who they are --------------------------
odd = np.zeros(864, dtype=np.float32)
odd[500] = 10.0
before = m.hist(a)[100]
for _ in range(1):
    m.remember(a, odd, 0.09)
assert m.hist(a)[100] > before * 0.4, "a single strange stage must not wipe out what was known"

# --- it survives a restart ------------------------------------------------
again = TrackMemory(tmp)
assert again.profile(a) is not None and again.profile(a)["seen"] == 3
assert np.allclose(again.hist(a), m.hist(a), atol=1e-6)

# --- forgetting ------------------------------------------------------------
again.remember(b, h2, 0.07)
again.forget(a)
assert again.profile(a) is None and again.profile(b) is not None, "forget one, keep the rest"
again.forget()
assert again.profile(b) is None

# --- rubbish in does not corrupt the store --------------------------------
m2 = TrackMemory(tmp)
m2.remember(a, np.zeros(864, dtype=np.float32), 0.05)      # all zeros: nothing to learn
assert m2.profile(a) is None
m2.remember(a, np.full(864, np.nan, dtype=np.float32), 0.05)
assert m2.profile(a) is None
m2.remember(Shooter("", ""), h1, 0.05)                      # no name, no key
assert not m2.people

# --- an unreadable store is not fatal -------------------------------------
bad = Path(tempfile.mkdtemp(prefix="ipsc-mem2-")) / "mem.json"
bad.write_text("{not json", encoding="utf8")
assert TrackMemory(bad).people == {}
print("OK")
