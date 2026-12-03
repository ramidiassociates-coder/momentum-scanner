@echo off
REM Starts the Momentum Scanner and opens it in your browser.
cd /d "%~dp0"
python -m streamlit run app.py
