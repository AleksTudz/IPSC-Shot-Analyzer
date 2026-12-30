"""Verbose logging, for working out what happened on somebody else's machine.

Once this is in other people's hands the interesting failures are the ones nobody can
reproduce: a codec that behaves differently, a screen at 150% scaling, a graphics driver
that refuses hardware decoding. A log the user can switch on and send back is the only
cheap way to see any of that.

Warnings and crashes are always recorded, whether or not verbose logging is on. Verbose
adds the running commentary - every ffmpeg command, every export step, every tracking
pass - which is far too much to keep on by default but is exactly what is needed once
something has gone wrong.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import platform
import sys
import traceback
from pathlib import Path
from typing import Optional

LOG_NAME = "ipsc-analyzer.log"
MAX_BYTES, KEEP = 3 * 1024 * 1024, 3

_log = logging.getLogger("ipsc")
_handler: Optional[logging.Handler] = None
_verbose = False


def log_dir() -> Path:
    from .folders import data_dir
    return data_dir()


def log_path() -> Path:
    return log_dir() / LOG_NAME


def is_on() -> bool:
    return _verbose


def setup(verbose: bool = False) -> None:
    """Start logging, or change how much of it. Safe to call again at any time."""
    global _handler, _verbose
    _verbose = bool(verbose)
    _log.setLevel(logging.DEBUG if verbose else logging.WARNING)
    if _handler is None:
        try:
            _handler = logging.handlers.RotatingFileHandler(
                log_path(), maxBytes=MAX_BYTES, backupCount=KEEP, encoding="utf8")
        except OSError:
            _handler = logging.StreamHandler(sys.stderr)   # read-only install, no home: say so loudly
        _handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        _log.addHandler(_handler)
        _log.propagate = False
    _handler.setLevel(logging.DEBUG if verbose else logging.WARNING)
    if verbose:
        _log.info("verbose logging on")
        for line in environment().splitlines():
            _log.info("  %s", line)


def info(msg: str, *a) -> None:
    _log.info(msg, *a)


def warn(msg: str, *a) -> None:
    _log.warning(msg, *a)


def error(msg: str, *a) -> None:
    _log.error(msg, *a)


def exception(msg: str, *a) -> None:
    """Always written, verbose or not - a crash is never noise."""
    _log.error(msg, *a)
    _log.error("%s", traceback.format_exc())


def step(what: str, **fields) -> None:
    """One line about a thing the app is doing, with its numbers. Verbose only."""
    if not _verbose:
        return
    bits = " ".join(f"{k}={v}" for k, v in fields.items())
    _log.info("%s%s", what, (" " + bits) if bits else "")


def environment() -> str:
    """Everything worth knowing about the machine, for pasting into a bug report."""
    out = []
    try:
        from . import __version__ as ver
    except Exception:
        ver = "?"
    out.append(f"IPSC Shot Analyzer {ver}")
    out.append(f"python {sys.version.split()[0]} on {platform.platform()}")
    out.append(f"machine {platform.machine()}  cpus {os.cpu_count()}")
    out.append(f"frozen {getattr(sys, 'frozen', False)}  exe {sys.executable}")
    for name, mod in (("PySide6", "PySide6"), ("numpy", "numpy"), ("cv2", "cv2"), ("scipy", "scipy")):
        try:
            m = __import__(mod)
            out.append(f"{name} {getattr(m, '__version__', '?')}")
        except Exception as exc:
            out.append(f"{name} MISSING ({exc.__class__.__name__})")
    try:
        from .media import ffmpeg_exe
        out.append(f"ffmpeg {ffmpeg_exe()}")
    except Exception as exc:
        out.append(f"ffmpeg UNAVAILABLE ({exc})")
    try:
        import sounddevice as sd
        out.append(f"sound default out: {sd.default.device}")
    except Exception as exc:
        out.append(f"sound UNAVAILABLE ({exc.__class__.__name__})")
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            for sc in app.screens():
                g = sc.geometry()
                out.append(f"screen {sc.name()} {g.width()}x{g.height()} @ {sc.devicePixelRatio():g}x")
    except Exception:
        pass
    out.append(f"log {log_path()}")
    return "\n".join(out)


def install_excepthook() -> None:
    """Record crashes even with verbose off, so a bug report has something in it."""
    prev = sys.excepthook

    def hook(kind, value, tb):
        try:
            _log.error("unhandled %s: %s", kind.__name__, value)
            _log.error("%s", "".join(traceback.format_exception(kind, value, tb)))
        except Exception:
            pass
        prev(kind, value, tb)

    sys.excepthook = hook
