@echo off
setlocal
REM Build IPSC Shot Analyzer on Windows.
REM
REM   build_windows.bat              folder build (fast to start)  -> dist\IPSC Shot Analyzer\
REM   build_windows.bat onefile      one portable .exe             -> dist\IPSC Shot Analyzer.exe
REM   build_windows.bat installer    one Setup.exe to hand out     -> dist\...-Setup.exe
REM
REM Nothing needs to be installed on the machine that runs the result: Python, Qt, OpenCV and
REM ffmpeg are all inside it. You only need Python here, on the machine doing the building.

set "APPNAME=IPSC Shot Analyzer"
set "MODE=%~1"
if "%MODE%"=="" set "MODE=folder"

where py >nul 2>&1 || (echo Python is not installed. Get 3.15 from python.org ^(not the Microsoft Store^). & exit /b 1)
py -3.15 -c "import sys; sys.exit(0 if sys.version_info[:2]>=(3,13) else 1)" 2>nul
if errorlevel 1 (
  echo Python 3.15 was not found. Install it from python.org - the Microsoft Store build cannot be packaged.
  exit /b 1
)

if not exist .venv315 (
  echo Making a build environment...
  py -3.15 -m venv .venv315 || exit /b 1
)
call .venv315\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install --upgrade -r requirements.txt "pyinstaller>=6.22" || exit /b 1

if /i "%MODE%"=="onefile" (
  set ONEFILE=1
  echo Building a single portable .exe ^(slower to start: it unpacks itself each time^)...
) else (
  echo Building the app folder...
)
pyinstaller --noconfirm --clean ipsc_analyzer.spec || exit /b 1

if /i "%MODE%"=="installer" (
  set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
  if not exist "%ISCC%" (
    echo.
    echo The app was built, but Inno Setup 6 is not installed, so no Setup.exe was made.
    echo Get it from https://jrsoftware.org/isdl.php and run this again with: build_windows.bat installer
    exit /b 0
  )
  "%ISCC%" packaging\installer.iss || exit /b 1
  echo.
  echo Done. Hand out the Setup.exe in dist\ - it is the only file anyone needs.
  exit /b 0
)

echo.
if /i "%MODE%"=="onefile" (
  echo Done: dist\%APPNAME%.exe  ^(one file; copy it anywhere and run it^)
) else (
  echo Done: dist\%APPNAME%\  ^(run "%APPNAME%.exe" inside it^)
  echo Zip that folder to share it, or run: build_windows.bat installer
)
endlocal
