"""Writes diagnose.txt explaining why the built app can't load python3XX.dll."""
import ctypes
import os
import platform
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "dist" / "IPSC Shot Analyzer"
lines = []


def out(s=""):
    print(s)
    lines.append(s)


def missing_deps(dll, folder):
    """DLLs imported by `dll` that Windows can't find in `folder` or the system."""
    try:
        import pefile
    except ImportError:
        return ["(install 'pefile' to list them)"]
    pe = pefile.PE(str(dll), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = ctypes.c_void_p
    bad = []
    for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        name = entry.dll.decode(errors="replace")
        local = folder / name
        if local.exists():
            continue
        if not k32.LoadLibraryExW(name, None, 0x00000800):   # search System32
            bad.append(name)
    return bad


def win_error_text(code):
    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.FormatMessageW(0x1000 | 0x200, None, code, 0, buf, len(buf), None)
    return buf.value.strip()


out("=== IPSC Shot Analyzer - diagnosis ===")
out(f"Windows       : {platform.platform()}  ({platform.machine()})")
out(f"Python        : {sys.version.split()[0]}  {sys.executable}")
out(f"Base Python   : {sys.base_prefix}")
out(f"Free-threaded : {bool(sysconfig.get_config_var('Py_GIL_DISABLED'))}")
out(f"Store Python  : {'WindowsApps' in sys.base_prefix or 'WindowsApps' in sys._base_executable}")
out(f"Conda Python  : {(Path(sys.base_prefix) / 'conda-meta').exists()}")
try:
    import PyInstaller
    out(f"PyInstaller   : {PyInstaller.__version__}")
except Exception:
    out("PyInstaller   : not installed in this environment")

sys.path.insert(0, str(Path(__file__).parent))
from fix_python_dll import python_dll  # noqa: E402

src = python_dll()
out(f"Python DLL    : {src}  exists={bool(src and src.exists())}")
out(f"Project path  : {ROOT}")
out(f"  length {len(str(ROOT))}, non-ASCII chars: {any(ord(c) > 127 for c in str(ROOT))}, OneDrive: {'onedrive' in str(ROOT).lower()}")

# Smart App Control blocks unsigned DLLs - a common cause of exactly this error.
try:
    r = subprocess.run(["reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy",
                        "/v", "VerifiedAndReputablePolicyState"], capture_output=True, text=True)
    val = r.stdout.strip().split()[-1] if r.returncode == 0 else "not present"
    out(f"Smart App Control: {dict(zip(['0x0', '0x1', '0x2'], ['off', 'ON (blocks unsigned DLLs)', 'evaluation mode (may block)'])).get(val, val)}")
except Exception as e:
    out(f"Smart App Control: unknown ({e})")

out()
internal = APP / "_internal"
if not APP.exists():
    out(f"No built app found at {APP} - run build_windows.bat first.")
else:
    name = src.name if src else f"python{sys.version_info[0]}{sys.version_info[1]}.dll"
    target = internal / name
    out(f"App folder    : {APP}")
    for f in (name, "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        out(f"  _internal\\{f:<20} {'present' if (internal / f).exists() else 'MISSING'}")
    if target.exists():
        # Load it exactly like the app does, and report Windows' own reason if it fails.
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.LoadLibraryExW.restype = ctypes.c_void_p
        k32.SetDllDirectoryW(str(internal))
        h = k32.LoadLibraryExW(str(target), None, 0x00000008)  # LOAD_WITH_ALTERED_SEARCH_PATH
        if h:
            out("  Loading the DLL: OK - Windows can load it from the app folder.")
            out("  -> If the app still fails, you are probably starting a copied .exe or a")
            out("     symbolic link. Start it from the Desktop shortcut or from the dist folder.")
        else:
            code = ctypes.get_last_error()
            out(f"  Loading the DLL: FAILED, Windows error {code}: {win_error_text(code)}")
            if code in (4551, 4556, 1260, 225):
                out("  -> Windows is BLOCKING the file (Smart App Control / app control policy /")
                out("     antivirus). Use run_from_source.bat, or turn off Smart App Control in")
                out("     Windows Security > App & browser control.")
            elif code == 126:
                for dep in missing_deps(target, internal):
                    out(f"     missing dependency: {dep}")
                out("  -> A file the DLL depends on is missing (usually the Visual C++ runtime).")
                out("     Install https://aka.ms/vs/17/release/vc_redist.x64.exe and rebuild.")
            elif code == 193:
                out("  -> 32/64-bit mismatch. Install the 64-bit Python 3.15 and rebuild.")
    else:
        out("  -> The DLL was never copied into the app. Rebuild; the build script now repairs this.")

(ROOT / "diagnose.txt").write_text("\n".join(lines), encoding="utf-8")
out()
out(f"Saved to {ROOT / 'diagnose.txt'}")
