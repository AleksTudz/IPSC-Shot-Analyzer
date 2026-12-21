@echo off
REM Explains why the built app can't load python315.dll and saves the result to diagnose.txt
cd /d "%~dp0"
if exist .venv315\Scripts\python.exe (
  .venv315\Scripts\python.exe tools\diagnose.py
) else (
  py -3.15 tools\diagnose.py || python tools\diagnose.py
)
echo.
echo Send the contents of diagnose.txt if the app still won't start.
pause
