"""Where the app keeps its own files.

On its own, and importing nothing heavy: the settings, the log and the language are needed before the loading
screen shows, and numpy and scipy are what it is there to wait for.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    d = base / "IPSC Shot Analyzer"
    d.mkdir(parents=True, exist_ok=True)
    return d
