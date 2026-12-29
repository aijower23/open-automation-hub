@echo off
setlocal
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)
python editor.py --open-browser %*
if errorlevel 1 pause
