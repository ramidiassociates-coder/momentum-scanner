@echo off
title Aasha Signals
REM Starts Aasha Signals and opens it in your browser.
cd /d "%~dp0"

REM If the app is already running, just open it in the browser.
powershell -NoProfile -Command "try { (New-Object Net.Sockets.TcpClient('127.0.0.1', 8501)).Close(); exit 0 } catch { exit 1 }"
if %errorlevel%==0 (
    start "" http://localhost:8501
    exit /b
)

REM Get the latest version from GitHub (skipped automatically if offline).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1"

python -c "import streamlit" 2>nul || python -m pip install -r requirements.txt
python -m streamlit run app.py --server.port 8501
if errorlevel 1 (
    echo.
    echo Aasha Signals could not start. Please send a photo of this window.
    pause
)
