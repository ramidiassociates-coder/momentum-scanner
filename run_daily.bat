@echo off
REM Windows: schedule this with Task Scheduler for 4:15 PM on weekdays (after NSE close)
cd /d "%~dp0"
if not exist results mkdir results
python scanner.py >> results\scan_log.txt 2>&1
