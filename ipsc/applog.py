"""The log, for working out what happened on somebody else's machine.

Once this is in other people's hands the interesting failures are the ones nobody can
reproduce: a codec that behaves differently, a screen at 150% scaling, a graphics driver
that refuses hardware decoding. A log the user can send back is the only cheap way to see
any of that.

Always written, and only the major things: that the app was started and closed, what was analysed
and exported and how it went, errors the user was shown, a fetch or a job that failed, saved
things that couldn't be read or written, crashes, and that the window stood still.

Verbose writes everything, and is for finding out why something fails: every error that was
caught and worked around without a word and where it came from, every message box, what Qt
complains about, every fetch, every ffmpeg command and tracking pass.

It is the user's file, and may be sent to somebody. So no shooter names and no results are
written on purpose, and the home folder is written as ~. Names of films and matches' links
are there, since they are needed.
"""
from __future__ import annotations

import atexit
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading
import time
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


class _Plain(logging.Formatter):
    """Without the name of the user, which is in every path."""

    def format(self, record):
        return at_home(super().format(record))


def at_home(text: str) -> str:
    home = os.path.expanduser("~")
    if len(home) > 3:
        for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            text = re.sub(re.escape(h), "~", text, flags=re.I if os.name == "nt" else 0)
    return text


def setup(verbose: bool = False) -> None:
    """Start logging, or change how much of it. Safe to call again at any time."""
    global _handler, _verbose
    _verbose = bool(verbose)
    _log.setLevel(logging.DEBUG if verbose else logging.INFO)
    if _handler is None:
        try:
            _handler = logging.handlers.RotatingFileHandler(
                log_path(), maxBytes=MAX_BYTES, backupCount=KEEP, encoding="utf8")
        except OSError:
            _handler = logging.StreamHandler(sys.stderr)   # read-only install, no home: say so loudly
        _handler.setFormatter(_Plain(
            "%(asctime)s %(levelname)-7s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        _log.addHandler(_handler)
        _log.propagate = False
    _handler.setLevel(logging.DEBUG if verbose else logging.INFO)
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
    """An error and where it came from."""
    _log.error(msg, *a)
    _log.error("%s", traceback.format_exc())


_times: dict = {}


def _again(key) -> int:
    """How many times this has happened, or 0 when it has been said often enough. A timer can fail thirty times a second."""
    n = _times[key] = _times.get(key, 0) + 1
    return n if n <= 3 or n in (10, 100, 1000, 10000) else 0


def quiet(what: str, *a, major: bool = False) -> None:
    """For an except that carries on without telling the user. what: what didn't work, in plain words.

    Verbose only, unless it is major: something the user saved or taught the app is lost or wasn't kept. A file that
    simply isn't there is never mentioned: most often that is the first time."""
    if not (_verbose or major):
        return
    try:
        kind, e, tb = sys.exc_info()
        if e is None or isinstance(e, FileNotFoundError):
            return
        n = _again((what, kind, str(e)[:80]))
        if not n:
            return
        last = traceback.extract_tb(tb)[-1]
        _log.warning("%s: %s: %s (%s:%s)%s", what % a if a else what, kind.__name__, e, os.path.basename(last.filename), last.lineno,
                     f" [{n} times]" if n > 1 else "")
        if _verbose:
            _log.debug("%s", "".join(traceback.format_exception(kind, e, tb)))
    except Exception:  # noqa: BLE001 - the log must never be what goes wrong
        pass


def _fields(what, fields) -> str:
    return " ".join([what, *(f"{k}={v}" for k, v in fields.items())])


def did(what: str, **fields) -> None:
    """One line about something major and how it went. Always written."""
    _log.info("%s", _fields(what, fields))


def step(what: str, **fields) -> None:
    """One line about a thing the app is doing, with its numbers. Verbose only."""
    if _verbose:
        _log.info("%s", _fields(what, fields))


def recent(n: int = 25) -> str:
    """The latest warnings and errors, for a bug report."""
    try:
        with open(log_path(), "rb") as fh:
            fh.seek(max(0, os.path.getsize(log_path()) - 400_000))
            lines = fh.read().decode("utf8", "replace").splitlines()
    except OSError:
        return ""
    return "\n".join([q for q in lines if re.match(r"\S+ \S+ (WARNING|ERROR)", q)][-n:])


# ------------------------------------------------------------------ what nobody asked to have written
def watch() -> None:
    """Everything that can go wrong without the code around it knowing. Once, at the start."""
    install_excepthook()
    from . import __version__
    did("started", version=__version__, system=platform.platform(), packaged=bool(getattr(sys, "frozen", False)))
    _last_time()


def watch_window(app) -> None:
    """The same for the windows, once there is an app."""
    _qt_messages()
    _boxes()
    _standstill(app)


_mark = None                            # held open, and locked, for as long as the app runs


def _locked(fh) -> bool:
    """Take the file for this process alone. The system lets go of it however the process ends, which is the point."""
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(4096)                               # beyond the text, so that it can still be read
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _last_time() -> None:
    """Whether the app was ended properly the last time. A crash in a library takes Python with it, and leaves only this."""
    global _mark
    import faulthandler
    try:
        mark, crash = log_dir() / "running", log_dir() / "crash.txt"
        fh = open(mark, "a+b")                          # noqa: SIM115 - open as long as the app is
        if not _locked(fh):
            fh.close()
            return                                      # open twice: the first one keeps the mark
        fh.seek(0)
        was = fh.read(200).decode("utf8", "replace").strip("\0 \n")
        if was:
            _log.error("the app wasn't closed properly the last time (started %s). It crashed, was ended, or the computer was "
                       "turned off", was)
            said = crash.read_text(encoding="utf8", errors="replace").strip() if crash.exists() else ""
            if said:
                _log.error("what it was doing then:\n%s", said[-6000:])
        fh.truncate(0)
        fh.write(time.strftime("%Y-%m-%d %H:%M").encode())
        fh.flush()
        _mark = fh
        faulthandler.enable(open(crash, "w", encoding="utf8"), all_threads=True)    # noqa: SIM115
        atexit.register(_ended)
    except Exception:  # noqa: BLE001
        quiet("crashes can't be kept track of", major=True)


def _ended() -> None:
    did("closed")
    try:
        _mark.truncate(0)
        _mark.flush()
    except (OSError, ValueError, AttributeError):
        pass


def _qt_messages() -> None:
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    def heard(kind, where, text):
        if kind in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
            return step("Qt: " + text)
        n = _again(("qt", text[:120])) if _verbose or kind != QtMsgType.QtWarningMsg else 0
        if n:
            (_log.warning if kind == QtMsgType.QtWarningMsg else _log.error)("Qt: %s%s", text, f" [{n} times]" if n > 1 else "")
    qInstallMessageHandler(heard)


def _boxes() -> None:
    """What the user was told goes in the log as it was said, and from where in the code. Plain information only in verbose."""
    from PySide6.QtWidgets import QMessageBox

    def wrap(name, level):
        real = getattr(QMessageBox, name)

        def box(*a, **k):
            if level == logging.INFO and not _verbose:
                return real(*a, **k)
            try:
                f = sys._getframe(1)
                said = [q for q in a if isinstance(q, str)]
                _log.log(level, "shown to the user (%s:%s): %s", os.path.basename(f.f_code.co_filename), f.f_lineno,
                         " | ".join(" ".join(re.sub(r"<[^>]+>", " ", q).split())[:600] for q in said[:2]))
            except Exception:  # noqa: BLE001
                pass
            return real(*a, **k)
        setattr(QMessageBox, name, staticmethod(box))
    for name, level in (("critical", logging.ERROR), ("warning", logging.WARNING), ("information", logging.INFO)):
        wrap(name, level)


STILL = 8.0                             # seconds without an answer before it is written down


def _standstill(app) -> None:
    """Write down what the app was doing when its window stopped answering."""
    from PySide6.QtCore import QTimer
    beat, main = [time.monotonic()], threading.main_thread().ident
    timer = QTimer(app)
    timer.timeout.connect(lambda: beat.__setitem__(0, time.monotonic()))
    timer.start(1000)

    def look():
        said, before = 0.0, time.monotonic()
        while True:
            time.sleep(1.0)
            now = time.monotonic()
            if now - before > 4:                        # the computer was asleep, not the app
                beat[0] = now
            before, still = now, now - beat[0]
            if still > STILL and not said:
                said = beat[0]
                f = sys._current_frames().get(main)
                _log.warning("the window hasn't answered for %.0f s. It is here:\n%s", still, "".join(traceback.format_stack(f)[-8:]) if f else "?")
            elif said and beat[0] > said:
                _log.warning("the window answers again after %.0f s", beat[0] - said)
                said = 0.0
    threading.Thread(target=look, daemon=True, name="standstill").start()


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
    """Record crashes even with verbose off, so a bug report has something in it. In every thread."""
    prev = sys.excepthook

    def write(where, kind, value, tb):
        try:
            n = _again((where, kind, str(value)[:80]))
            if n:
                _log.error("unhandled %s%s: %s%s", kind.__name__, where, value, f" [{n} times]" if n > 1 else "")
                _log.error("%s", "".join(traceback.format_exception(kind, value, tb)))
        except Exception:
            pass

    def hook(kind, value, tb):
        if not issubclass(kind, KeyboardInterrupt):
            write("", kind, value, tb)
        prev(kind, value, tb)

    def in_thread(a):
        if a.exc_type is not SystemExit:
            write(f" in thread {a.thread.name if a.thread else '?'}", a.exc_type, a.exc_value, a.exc_traceback)

    def in_passing(a):
        write(f" in passing ({a.err_msg or 'while tidying up'})", a.exc_type, a.exc_value, a.exc_traceback)

    sys.excepthook, threading.excepthook, sys.unraisablehook = hook, in_thread, in_passing
