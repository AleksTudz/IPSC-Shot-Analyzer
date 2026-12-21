@echo off
setlocal
REM Sets the app up to run directly on your installed Python 3.15 (no PyInstaller .exe, so no
REM "Failed to load Python DLL") and puts an "IPSC Shot Analyzer" shortcut on the Desktop.
cd /d "%~dp0"

set "PY="
py -3.15 -c "import sys" >nul 2>&1 && set "PY=py -3.15"
if not defined PY python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 15) else 1)" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.15 was not found. Install it from https://www.python.org/downloads/
  pause & exit /b 1
)

if exist .venv315\Scripts\python.exe (
  .venv315\Scripts\python.exe -c "import sys" >nul 2>&1 || rmdir /s /q .venv315
)
if not exist .venv315\Scripts\python.exe %PY% -m venv .venv315
if not exist .venv315\Scripts\pythonw.exe (
  echo Could not create the Python environment in .venv315.
  pause & exit /b 1
)
.venv315\Scripts\python.exe -m pip install --upgrade pip
.venv315\Scripts\python.exe -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
  echo Installing the libraries failed - check your internet connection and try again.
  pause & exit /b 1
)

REM quick self-test: can Python load everything the app needs?
.venv315\Scripts\python.exe -c "import PySide6.QtWidgets, cv2, numpy, scipy, imageio_ffmpeg; print('Libraries OK')"
if errorlevel 1 (
  echo A library failed to load - send me the red text above.
  pause & exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'IPSC Shot Analyzer.lnk')); $s.TargetPath=(Resolve-Path '.venv315\Scripts\pythonw.exe').Path; $s.Arguments='\"' + (Resolve-Path 'app.py').Path + '\"'; $s.WorkingDirectory=(Get-Location).Path; $s.Save()"

echo.
echo ======================================================================
echo  Done. Start the app from the "IPSC Shot Analyzer" shortcut on your
echo  Desktop. (It replaces the old shortcut to the built .exe.)
echo  Keep this project folder where it is - the shortcut runs it from here.
echo ======================================================================
pause
