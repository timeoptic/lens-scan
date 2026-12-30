@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Lens Scan
set PYTHONIOENCODING=utf-8
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
start "" /min cmd /c "timeout /t 6 >nul & start http://localhost:8095"
.venv\Scripts\python server\app.py
pause
