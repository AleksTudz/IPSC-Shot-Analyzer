"""A shooter lost in the sprint is found from a later moment, by following everybody back."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from ipsc import autofind, follow, people, refind

A, H = 16 / 9, 0.09
T = np.arange(0, 40, 1 / 24)
box = lambda x, y: (x - 0.02, y - H / 2, 0.04, H)
run = lambda t, start, x0, y0, far: (x0 - far * np.clip((t - start) / 2, 0, 1), y0)
WAYS = {"shooter": lambda t: run(t, 20, 0.50, 0.80, 0.20), "ro": lambda t: run(t, 21, 0.55, 0.86, 0.10),
        "bystander": lambda t: (0.10, 0.90)}
calls = []


def people_at(path, t, crowd):
    return [{"box": box(*w(t)), "person": 0.7} for w in WAYS.values()]


def fake_follow(path, lo, hi, b, t, progress=None, sizes=None, **k):
    """From a moment after the sprint everybody is followed well; the app is told who by the box."""
    x, y = b[0] + b[2] / 2, b[1] + b[3] / 2
    who = min(WAYS, key=lambda n: np.hypot(WAYS[n](t)[0] - x, WAYS[n](t)[1] - y))
    calls.append((who, round(t, 1)))
    if sizes is not None:
        sizes.append(H)
    return [(q, *WAYS[who](q)) for q in T if lo <= q <= hi], []


people.close_detector = lambda: object()
autofind.people_at, follow.follow = people_at, fake_follow
crowd = {"tracks": [], "mats": {}, "shape": (540, 960)}

# --- clicked before the sprint, lost in it, and then somebody else was followed ------------
bad = [(q, *WAYS["shooter"](q)) for q in T if q < 20.2] + [(q, *WAYS["bystander"](q)) for q in T if q > 22.4]
got = refind.from_elsewhere("x", 10.0, box(0.50, 0.80), bad, 0, 40, crowd, A, 40)
assert got, "nobody was found from another moment"
off = max(np.hypot(x - WAYS["shooter"](q)[0], y - WAYS["shooter"](q)[1]) for q, x, y in got[0])
assert off < 1e-6 and got[1], "the wrong person was taken"

# --- a line without a break is left alone, and costs nothing ------------------------------
calls.clear()
good = [(q, *WAYS["shooter"](q)) for q in T]
assert refind.from_elsewhere("x", 10.0, box(0.50, 0.80), good, 0, 40, crowd, A, 40) is None and not calls

# --- the RO was picked, but a shadow was much faster: it belongs to the shooter -------------
speed = lambda n: autofind._top_speed(np.array([(q, x * 960, y * 540) for q, x, y in ((q, *WAYS[n](q)) for q in T)]))[0]
ro = {"t": 30.0, "box": box(*WAYS["ro"](30)), "speed": speed("ro"), "at": 22.0, "person": 0.8}
shadow = {"t": 21.0, "box": box(0.4, 0.8), "speed": speed("shooter"), "at": 21.0, "person": 0.0}
found = refind.who_ran("x", {**ro, "others": [shadow]}, crowd, A, 40)
assert found and abs(found["box"][0] - box(*WAYS["shooter"](found["t"]))[0]) < 1e-6, "still not the shooter"

# --- without a clearly faster shadow, whoever was picked stays ------------------------------
calls.clear()
slow = {**shadow, "speed": 1.2 * ro["speed"]}
assert refind.who_ran("x", {**ro, "others": [slow]}, crowd, A, 40) is None and not calls
print("lost in the sprint, found from after it; good traces and clear picks are left alone")
