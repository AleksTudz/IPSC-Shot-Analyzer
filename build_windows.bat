@echo off
setlocal
REM Builds "dist\IPSC Shot Analyzer\IPSC Shot Analyzer.exe" and puts a shortcut on the Desktop.
REM Needs Python 3.15 from python.org (not the Microsoft Store, not the free-threaded "3.15t" build).
cd /d "%~dp0"
set "APPNAME=IPSC Shot Analyzer"

REM ---- find Python 3.15 -------------------------------------------------------
set "PY="
py -3.15 -c "import sys" >nul 2>&1 && set "PY=py -3.15"
if defined PY goto have_python
python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 15) else 1)" >nul 2>&1 && set "PY=python"
if defined PY goto have_python
echo.
echo Python 3.15 was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo or with the Python install manager run:  py install 3.15
goto fail

:have_python
REM ---- refuse Python builds that PyInstaller can't package properly -------------
%PY% -c "import sys, sysconfig; sys.exit(3 if sysconfig.get_config_var('Py_GIL_DISABLED') else (2 if 'WindowsApps' in sys.executable else 0))"
if errorlevel 3 goto free_threaded
if errorlevel 2 goto store_python

REM ---- virtual environment (re-created if it is broken or from another Python) --
if exist .venv315\Scripts\python.exe (
  .venv315\Scripts\python.exe -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 15) else 1)" >nul 2>&1 || rmdir /s /q .venv315
)
if not exist .venv315\Scripts\python.exe %PY% -m venv .venv315
if not exist .venv315\Scripts\python.exe goto venv_failed
call .venv315\Scripts\activate.bat
python -m pip install --upgrade pip
pip install --upgrade -r requirements.txt "pyinstaller>=6.22"
if errorlevel 1 goto pip_failed

REM ---- build (clean, no UPX compression – UPX'd DLLs often get blocked by antivirus)
if exist "dist\%APPNAME%" rmdir /s /q "dist\%APPNAME%"
pyinstaller --noconfirm --clean --noupx --windowed --name "%APPNAME%" --collect-all imageio_ffmpeg --collect-submodules keyring --collect-all sounddevice --collect-all _sounddevice_data ^
  --add-data "ipsc/fonts:ipsc/fonts" --add-data "ipsc/ai_models:ipsc/ai_models" ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml --exclude-module PySide6.QtPdf ^
  --exclude-module tkinter --exclude-module matplotlib app.py
if errorlevel 1 goto build_failed

REM ---- check the result -----------------------------------------------------------
if not exist "dist\%APPNAME%\%APPNAME%.exe" goto build_failed
REM Always make sure the Python DLL and the Visual C++ runtime it needs are in the app folder
python tools\fix_python_dll.py "dist\%APPNAME%"
if not exist "dist\%APPNAME%\_internal\python315.dll" goto dll_missing
REM Try loading the DLL the way the app does and explain any refusal (saved to diagnose.txt)
python tools\diagnose.py

REM ---- Desktop shortcut, so the .exe never has to be moved away from its _internal folder
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '%APPNAME%.lnk')); $s.TargetPath=(Resolve-Path 'dist\%APPNAME%\%APPNAME%.exe').Path; $s.WorkingDirectory=(Resolve-Path 'dist\%APPNAME%').Path; $s.Save()" >nul 2>&1

echo.
echo ==========================================================================
echo  Done. Start the app from the "%APPNAME%" shortcut on your Desktop,
echo  or from  dist\%APPNAME%\%APPNAME%.exe
echo  If you move it, move the WHOLE "dist\%APPNAME%" folder - never just the .exe.
echo ==========================================================================
pause
exit /b 0

:free_threaded
echo.
echo This is the free-threaded Python build, python3.15t - it can't be packaged.
echo Install the normal Python 3.15 from python.org and run this script again.
goto fail

:store_python
echo.
echo This Python comes from the Microsoft Store - PyInstaller can't package it properly.
echo Uninstall it in Settings - Apps, install Python 3.15 from python.org, then run this again.
goto fail

:venv_failed
echo.
echo Could not create the Python environment in .venv315.
goto fail

:pip_failed
echo.
echo Installing the libraries failed - check your internet connection and run this again.
goto fail

:build_failed
echo.
echo The build failed - scroll up for the first red ERROR line and send it to me.
goto fail

:dll_missing
echo.
echo The build finished, but python315.dll is missing from dist\%APPNAME%\_internal
echo and could not be copied in automatically.
echo This is almost always antivirus removing it. Open Windows Security - Virus and threat
echo protection - Protection history, restore the file and allow it, or add this folder
echo as an exclusion, then run this script again:
echo   %CD%
goto fail

:fail
echo.
pause
exit /b 1
