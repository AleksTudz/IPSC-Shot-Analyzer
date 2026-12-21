"""Copy the running Python's DLL (and the MSVC runtime it needs) into a PyInstaller
app folder if the build left them out.  Usage:  python fix_python_dll.py "dist\\IPSC Shot Analyzer"
"""
import ctypes
import os
import shutil
import sys
from pathlib import Path


def python_dll() -> Path | None:
    """Path of the pythonXY.dll this interpreter is actually running from."""
    if os.name != "nt":
        return None
    handle = getattr(sys, "dllhandle", None)
    if handle:
        buf = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(handle), buf, len(buf)):
            return Path(buf.value)
    name = f"python{sys.version_info[0]}{sys.version_info[1]}.dll"
    for d in (sys.base_prefix, os.path.dirname(sys._base_executable), sys.prefix):
        for sub in ("", "DLLs", "Library/bin", "bin"):
            p = Path(d, sub, name)
            if p.exists():
                return p
    return None


def main(app_dir: str) -> int:
    internal = Path(app_dir) / "_internal"
    if not internal.is_dir():
        print(f"[fix] no _internal folder in {app_dir}")
        return 1
    dll = python_dll()
    if dll is None:
        print("[fix] could not locate the Python DLL of this interpreter")
        return 1
    copied = []
    targets = [dll, dll.with_name("python3.dll")]
    # Visual C++ runtime: next to python.exe, or else from Windows' System32
    sysdir = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for rt in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        for d in (dll.parent, Path(sys.base_prefix), sysdir):
            if (d / rt).exists():
                targets.append(d / rt)
                break
        else:
            print(f"[fix] WARNING: {rt} not found on this PC - install the Visual C++ runtime:")
            print("[fix]   https://aka.ms/vs/17/release/vc_redist.x64.exe")
    for src in targets:
        dst = internal / src.name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
            copied.append(src.name)
    print("[fix] copied: " + (", ".join(copied) if copied else "nothing needed"))
    return 0 if (internal / dll.name).exists() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "dist/IPSC Shot Analyzer"))
