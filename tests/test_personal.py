"""AI memory: a corrected stage is replaced (not duplicated) when corrected again, each shooter gets a
personal model weighted to their own stages, and stages learned before the gun-movement features
existed still count."""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ipsc import learn  # noqa: E402
from ipsc.models import Shooter  # noqa: E402

rng = np.random.default_rng(3)
N = len(learn.HUD_FEATURES)


def stage(shift, n=30):
    """Shots and non-shots separated along feature 0; `shift` moves where a shooter's shots sit."""
    y = (rng.random(n) < 0.5).astype(int)
    X = rng.normal(0, 1, (n, N))
    X[:, 0] += np.where(y == 1, 2.0 + shift, -1.0)
    X[:, 5] += np.where(y == 1, shift, 0.0)          # this shooter's personal "style"
    return X, y


b = learn.Brain(Path(tempfile.mkdtemp()) / "brain.json")
anna, erik = learn.shooter_key(Shooter("Anna", "Berg")), learn.shooter_key(Shooter("Erik", "Lind"))
assert anna == "anna berg"

# a stage corrected three times is still one stage
for _ in range(3):
    b.add_stage("hud", "stage-1", *stage(0.0), shooter=anna, manual=True)
assert b.ready_counts("hud")[0] == 1
b.add_stage("hud", "stage-2", *stage(0.0), shooter=anna, manual=True)
b.add_stage("hud", "stage-3", *stage(3.0), shooter=erik, manual=True)
assert b.ready_counts("hud")[3], b.status("hud")
assert b.shooter_stages("hud", anna) == 2 and b.shooter_stages("hud", erik) == 1
print(b.status("hud", anna))

# personal models differ from the general one and fit their shooter better
gen, pa, pe = b.model("hud"), b.model("hud", anna), b.model("hud", erik)
assert pa is not gen and pe is not gen and b.model("hud", "nobody") is gen
Xe, ye = stage(3.0, 400)
acc = lambda m: float(((m.prob(Xe) >= 0.5) == ye).mean())
print(f"Erik-style bangs: general model {acc(gen):.3f}, Erik's personal model {acc(pe):.3f}")
assert acc(pe) >= acc(gen)

# a stage stored before the gun-movement features (14 columns) still trains
Xo, yo = stage(0.0)
b.add_stage("hud", "old", Xo[:, :14], yo, shooter=anna)
X, y, w = b._data("hud", anna)
assert X.shape[1] == N and np.isnan(X).any()
m = b.model("hud", anna)
assert np.isfinite(m.prob(stage(0.0)[0])).all()

# saved and loaded
b2 = learn.Brain(b.path)
assert b2.ready_counts("hud")[0] == 4 and b2.shooter_stages("hud", erik) == 1
print("OK")
