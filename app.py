"""IPSC Shot Analyzer – desktop entry point."""
import os
import sys

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from ipsc.ui.main_window import MainWindow


def app_icon() -> QIcon:
    """The window and taskbar icon, wherever the app is running from.

    Frozen builds unpack their data beside the executable or into _MEIPASS; from a checkout it sits
    next to this file. An empty QIcon is harmless if none of them is there.
    """
    roots = [getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(sys.argv[0])),
             os.path.dirname(os.path.abspath(__file__))]
    for root in [r for r in roots if r]:
        for name in ("icon.ico", "icon.png"):
            p = os.path.join(root, "assets", name)
            if os.path.exists(p):
                return QIcon(p)
    return QIcon()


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
    check("window", w.isVisible())
    print("self-test passed" if ok else "self-test FAILED")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from ipsc import applog, settings as _st
    # Crashes are recorded whatever the setting says; verbose adds the commentary. Started
    # before the window, so a failure while building it still lands in the log.
    applog.install_excepthook()
    try:
        applog.setup(bool(_st.get().verbose_log))
    except Exception:
        applog.setup(False)
    app = QApplication(sys.argv)
    app.setApplicationName("IPSC Shot Analyzer")
    app.setWindowIcon(app_icon())
    if sys.platform.startswith("win"):
        # without its own AppUserModelID Windows groups the window under python.exe and shows that
        # icon in the taskbar instead of ours
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("app.ipsc.shotanalyzer")
        except Exception:
            pass
    dark_palette(app)
    w = MainWindow()
    w.show()
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) and sys.argv[1].endswith(".json"):
        from ipsc.models import Project
        with open(sys.argv[1], encoding="utf8") as fh:
            w.project_path = sys.argv[1]
            w.load_project(Project.from_json(fh.read()), analyze=False)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
