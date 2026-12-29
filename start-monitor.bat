@echo off
setlocal
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)
if not exist config.json (
    echo No config.json found. Run start-editor.bat and save a workflow first.
    pause
    exit /b 2
)
python monitor.py --check-config
if errorlevel 1 (
    pause
    exit /b 2
)
python monitor.py
if errorlevel 1 pause
