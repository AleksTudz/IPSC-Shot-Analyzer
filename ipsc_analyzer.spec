# -*- mode: python ; coding: utf-8 -*-
"""Build recipe for IPSC Shot Analyzer.

One spec for all three platforms and for both shapes of build:

    pyinstaller ipsc_analyzer.spec                 -> a folder (fast to start)
    ONEFILE=1 pyinstaller ipsc_analyzer.spec       -> a single executable

Everything the app needs is inside, including ffmpeg, the Qt libraries, the fonts and the person
detector: there is nothing for the person running it to install.
"""
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_data_files

APP = "IPSC Shot Analyzer"
ONEFILE = os.environ.get("ONEFILE", "") not in ("", "0", "false", "False")
WIN, MAC = sys.platform.startswith("win"), sys.platform == "darwin"

datas = [("ipsc/fonts", "ipsc/fonts"), ("ipsc/lang", "ipsc/lang"), ("ipsc/ai_models", "ipsc/ai_models"), ("ipsc/retro_data", "ipsc/retro_data"), ("assets", "assets")]
binaries = []
hiddenimports = ["ipsc.ui.main_window"]

# ffmpeg is the single largest thing in the build. A slim binary dropped in vendor/ is used in
# preference to the very large one the imageio-ffmpeg wheel carries (see media._find_ffmpeg); the
# wheel's copy is only bundled when there is no vendored one.
VENDOR = os.path.join("vendor", "ffmpeg.exe" if WIN else "ffmpeg")
if os.path.isfile(VENDOR):
    binaries += [(VENDOR, "ffmpeg")]
    print(f"[spec] bundling the vendored ffmpeg ({os.path.getsize(VENDOR) / 1e6:.0f} MB)")
else:
    datas += [(f, d) for f, d in collect_data_files("imageio_ffmpeg", include_py_files=False)
              if "binaries" in d or "binaries" in f]
    print("[spec] no vendor/ffmpeg - falling back to the imageio-ffmpeg copy, which is much larger")

# sound output (PortAudio) and the system keyring (only used to clear away old logins) need their own data and back-ends
for pkg in ("sounddevice", "_sounddevice_data"):
    try:
        b, d, h = collect_all(pkg)
        binaries += b
        datas += d
        hiddenimports += h
    except Exception:            # noqa: BLE001 - keyring/sound are optional at runtime
        pass
hiddenimports += ["keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService",
                  "keyring.backends.chainer", "keyring.backends.fail"]

# Qt ships a great deal this app never opens. Leaving it out roughly halves the download.
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel", "PySide6.QtWebSockets", "PySide6.QtQuick", "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtLocation",
    "PySide6.QtPositioning", "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtSerialPort",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtHelp", "PySide6.QtDesigner", "PySide6.QtUiTools",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtSensors", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtVirtualKeyboard",
    "PySide6.QtWebView", "shiboken6_generator",
    # developer tooling that is never used at run time
    "tkinter", "matplotlib", "IPython", "jupyter", "notebook", "pytest", "setuptools", "pip",
    "PIL", "pandas", "sympy", "numpy.distutils", "scipy.spatial.cKDTree",
]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

# platform-specific icon: .ico for Windows, .icns for macOS, built by tools/make_icons.py
icon = None
want = ["assets/icon.icns", "assets/icon.ico"] if sys.platform == "darwin" else \
       ["assets/icon.ico", "assets/icon.png"]
for cand in want + ["app.ico", "app.icns"]:
    if os.path.exists(cand):
        icon = cand
        break

common = dict(name=APP, debug=False, bootloader_ignore_signals=False, strip=False,
              upx=False,                 # UPX trips virus scanners and saves little here
              console=False, icon=icon)

if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], runtime_tmpdir=None, **common)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP)
    if MAC:
        app = BUNDLE(coll, name=f"{APP}.app", icon=icon, bundle_identifier="app.ipsc.shotanalyzer",
                     info_plist={"NSHighResolutionCapable": True,
                                 "NSMicrophoneUsageDescription": "Not used; required by the audio library.",
                                 "CFBundleShortVersionString": os.environ.get("APP_VERSION", "1.5.0")})
