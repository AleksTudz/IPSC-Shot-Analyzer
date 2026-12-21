@echo off
cd /d %~dp0
if not exist .venv315 (py -3.15 -m venv .venv315)
call .venv315\Scripts\activate
pip install -q --upgrade -r requirements.txt
python app.py
