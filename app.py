"""IPSC Shot Analyzer – desktop entry point."""
import json
import os
import sys

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

# Nothing heavy here: the loading screen has to show before numpy, OpenCV and scipy are loaded.


def asset(*names: str) -> str:
    """The first of these files in assets, or "" if none is there. See app_icon."""
    roots = [getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(sys.argv[0])),
             os.path.dirname(os.path.abspath(__file__))]
    for root in [r for r in roots if r]:
        for name in names:
            p = os.path.join(root, "assets", name)
            if os.path.exists(p):
                return p
    return ""


def app_icon() -> QIcon:
    """The window and taskbar icon, wherever the app is running from.

    Frozen builds unpack their data beside the executable or into _MEIPASS; from a checkout it sits
    next to this file. An empty QIcon is harmless if none of them is there.
    """
    p = asset("icon.ico", "icon.png")
    return QIcon(p) if p else QIcon()


def loading_screen():
    """On the screen already, or None: the app starts just as well without it."""
    try:
        from ipsc.ui.loading import LoadingScreen
        s = LoadingScreen(asset("icon.svg"))
        s.begin()
        return s
    except Exception:  # noqa: BLE001
        from ipsc import applog
        applog.exception("the loading screen couldn't be shown")
        return None


def dark_palette(app: QApplication):
    app.setStyle("Fusion")
    p = QPalette()
    base, alt, text = QColor(32, 34, 40), QColor(44, 47, 55), QColor(225, 228, 235)
    for role, c in [(QPalette.Window, base), (QPalette.WindowText, text), (QPalette.Base, QColor(24, 26, 31)),
                    (QPalette.AlternateBase, alt), (QPalette.ToolTipBase, alt), (QPalette.ToolTipText, text),
                    (QPalette.Text, text), (QPalette.Button, alt), (QPalette.ButtonText, text),
                    (QPalette.Highlight, QColor(0, 170, 200)), (QPalette.HighlightedText, QColor(0, 0, 0))]:
        p.setColor(role, c)
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(110, 110, 120))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(110, 110, 120))
    app.setPalette(p)


def selftest() -> int:
    """Start up, open the window, prove the pieces that live outside Python are really there, quit.

    A packaged build is checked with this before it is published: it is the difference between
    "PyInstaller finished" and "the thing actually runs on a machine with nothing installed".
    """
    import subprocess

    from ipsc.media import ffmpeg_exe
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(app_icon())
    dark_palette(app)
    splash = loading_screen()
    if splash:
        splash.load()
    from ipsc.ui.main_window import MainWindow
    w = MainWindow()
    w.show()
    app.processEvents()
    ok = True

    def check(name, good, detail=""):
        nonlocal ok
        ok = ok and good
        print(f"  {'ok  ' if good else 'FAIL'} {name}{(' – ' + detail) if detail else ''}")

    try:
        out = subprocess.run([ffmpeg_exe(), "-version"], capture_output=True, text=True, timeout=30)
        first = (out.stdout or out.stderr).splitlines()[0] if (out.stdout or out.stderr) else ""
        check("ffmpeg", out.returncode == 0, first[:60])
    except Exception as e:  # noqa: BLE001
        check("ffmpeg", False, str(e)[:60])
    import cv2
    check("opencv", bool(cv2.__version__), cv2.__version__)
    from ipsc.overlay import Style
    from ipsc.theme import default_theme
    check("fonts", Style(default_theme(), {}).font(20, "xb") is not None)
    from ipsc import people
    check("person detector", True, "available" if people.available() else "not bundled (optional)")
    from ipsc.ui.audio import list_output_devices
    check("sound", True, f"{len(list_output_devices())} output(s)")
    # Decode frames and trace a moving object through them, which is the whole machine the
    # "draw a box round the shooter" button drives. "ffmpeg answers --version" and "frames
    # actually decode and the tracker follows something" are different claims, and only the
    # second one tells somebody whose box refuses to work whether the fault is their build.
    try:
        import tempfile

        import numpy as np

        from ipsc import topdown_track
        from ipsc.media import iter_frames
        import imageio_ffmpeg
        W, H, N = 480, 270, 60
        with tempfile.TemporaryDirectory() as d:
            clip = os.path.join(d, "selftest.mp4")
            wr = imageio_ffmpeg.write_frames(clip, (W, H), fps=30, quality=6)
            wr.send(None)
            rng = np.random.default_rng(7)
            bg = (rng.integers(90, 140, (H, W, 3))).astype(np.uint8)       # gravel-ish noise
            for i in range(N):
                f = bg.copy()
                x = 60 + i * 4
                f[120:160, x:x + 22] = 30                                  # a dark body, moving
                wr.send(np.ascontiguousarray(f))
            wr.close()
            got = len(list(iter_frames(clip, 0.0, N / 30.0, width=W, fps=10.0)))
            pts = topdown_track.track_topdown(clip, 0.0, N / 30.0,
                                              (60 / W, 120 / H, 22 / W, 40 / H),
                                              seed_t=0.1, sizes=[], learned=[])
            check("video decoding", got > 5, f"{got} frames")
            check("shooter tracking", len(pts) > 5, f"{len(pts)} points")
    except Exception as e:  # noqa: BLE001
        check("shooter tracking", False, f"{type(e).__name__}: {e}"[:90])
    check("window", w.isVisible())
    check("loading screen", bool(splash and splash.painted and splash.target.isValid() and min(splash.fonts) >= 0))
    if splash:
        splash.finish()
    from ipsc import i18n, net
    n = net.context().cert_store_stats()["x509_ca"]
    check("secure connections", n > 0, f"{n} certificates")
    from ipsc import updates
    try:                                        # told, not required: a build machine may be out of requests
        got = updates.read(json.loads(updates._get(updates.API, 15).decode("utf-8")), "0.0.1").latest
        print("  info looking for a new version:", f"latest is {updates.name(got.version)}" if got else "no release for this computer")
    except Exception as e:  # noqa: BLE001
        print(f"  info looking for a new version: {type(e).__name__}: {e}"[:160])
    check("languages", all(len(i18n.table(c)) > 1000 for c in i18n.LANGUAGES if c != "en"),
          ", ".join(f"{c} {len(i18n.table(c))}" for c in i18n.LANGUAGES if c != "en"))
    try:
        import numpy as np
        from ipsc import people
        eye = people.close_detector()
        assert eye is not None, "the model file is missing"
        eye.detect(np.full((200, 200, 3), 120, np.uint8))
        print("ok   close-up person model")
    except Exception as e:               # noqa: BLE001
        ok = False
        print(f"FAIL close-up person model: {e}")
    from ipsc import applog
    applog.setup(False)
    applog.watch()
    check("crashes are kept track of", (applog.log_dir() / "running").exists() and not applog._alive("99999998") and applog._alive(str(os.getppid())))
    if os.environ.get("IPSC_BLOCKED"):          # the build's firewall test: "no", and then "yes" with a rule in place
        from ipsc import connection
        a = connection.check()
        print("  info connection:", a.say, "|", a.detail)
        for s in a.steps:
            print("      ", s.name, s.ok, s.say.replace("\n", " "))
        if os.environ["IPSC_BLOCKED"] == "yes":
            check("a firewall rule is noticed", not a.ok and a.steps[1].ok is False and "has a rule" in a.steps[1].say)
    print("self-test passed" if ok else "self-test FAILED")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        to = sys.argv[sys.argv.index("--selftest") + 1:]
        if to:                                  # a Windows build has no console to print on
            sys.stdout = sys.stderr = open(to[0], "w", encoding="utf-8", buffering=1)
            try:
                sys.exit(selftest())
            except Exception:  # noqa: BLE001 - or it ends in a box that nobody is there to close
                import traceback
                traceback.print_exc()
                sys.exit(1)
        sys.exit(selftest())
    from ipsc import applog, i18n
    # Crashes are recorded whatever the setting says. Started before the window, so a failure while building it
    # still lands in the log.
    applog.setup(False)
    applog.watch()
    if sys.platform.startswith("win"):
        # without its own AppUserModelID Windows groups the window under python.exe and shows that
        # icon in the taskbar instead of ours. It has to be set before the first window.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("app.ipsc.shotanalyzer")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("IPSC Shot Analyzer")
    app.setWindowIcon(app_icon())
    applog.watch_window(app)
    i18n.install_qt(app)
    dark_palette(app)
    splash = loading_screen()
    from ipsc.ui.update_dialog import may_start
    if not may_start(before_telling=splash.hide if splash else None):
        sys.exit(0)
    if splash:
        splash.load()
    from ipsc import settings as _st
    try:
        if _st.get().verbose_log:               # writes down the version of every part, and so loads them
            applog.setup(True)
    except Exception:  # noqa: BLE001 - unreadable settings: the window will say so
        applog.quiet("the settings couldn't be read", major=True)
    import threading

    from ipsc import ssi_forget
    from ipsc.folders import data_dir
    from ipsc.ui.main_window import MainWindow
    from ipsc.ui.ssi_dialog import SETTINGS_FILE
    threading.Thread(target=ssi_forget.forget, args=(data_dir() / SETTINGS_FILE,), daemon=True).start()
    w = MainWindow()
    if splash:
        splash.reached(1.0)
    w.show()
    if splash:
        splash.finish()
    w.look_for_update(asked=False)
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) and sys.argv[1].endswith(".json"):
        from ipsc.models import Project
        with open(sys.argv[1], encoding="utf8") as fh:
            w.project_path = sys.argv[1]
            w.load_project(Project.from_json(fh.read()), analyze=False)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
