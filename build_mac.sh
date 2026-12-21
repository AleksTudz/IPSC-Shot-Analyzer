#!/bin/bash
# Builds "dist/IPSC Shot Analyzer.app". Needs Python 3.15 from python.org.
set -e
cd "$(dirname "$0")"
[ -d .venv315 ] || python3.15 -m venv .venv315
source .venv315/bin/activate
python -m pip install --upgrade pip
pip install --upgrade -r requirements.txt "pyinstaller>=6.22"
pyinstaller --noconfirm --windowed --name "IPSC Shot Analyzer" --collect-all imageio_ffmpeg --collect-submodules keyring --collect-all sounddevice --collect-all _sounddevice_data --add-data "ipsc/fonts:ipsc/fonts" --add-data "ipsc/ai_models:ipsc/ai_models" \
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml --exclude-module PySide6.QtPdf --exclude-module tkinter --exclude-module matplotlib app.py
echo "Done: dist/IPSC Shot Analyzer.app (drag it to Applications)"
