"""Run every test file, each in a process of its own, and fail if any of them does.

    python tests/run_all.py [part of a name ...]

Not `unittest discover`: the files are scripts, and one that ends its process (test_sound does,
where there is no sound card) ended the whole run with "OK" and everything after it unrun.
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

here = Path(__file__).resolve().parent
files = [f for f in sorted(here.glob("test_*.py")) if not sys.argv[1:] or any(a in f.name for a in sys.argv[1:])]
env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}


def run(f):
    t = time.time()
    try:
        p = subprocess.run([sys.executable, str(f)], cwd=here.parent, env=env, timeout=900, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace")
        code, out = p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        code, out = "timeout", ""
    return f.name, code, out, time.time() - t


bad = 0
with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2 + 1)) as pool:
    for name, code, out, took in pool.map(run, files):
        if code != 0:
            bad += 1
            print(f"FAIL {name} ({code}, {took:.0f}s)")
            print("     " + "\n     ".join(out.strip().splitlines()[-6:]))
print(f"{len(files) - bad} of {len(files)} passed")
sys.exit(1 if bad else 0)
