@echo off
REM Starts Aasha Signals and opens it in your browser.
REM First fetches the latest version from GitHub, so this PC matches the online link.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1"
python -m pip install -q -r requirements.txt
python -m streamlit run app.py
