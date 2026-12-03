#!/bin/sh
# Mac/Linux: add to crontab (crontab -e) to run 4:15 PM IST on weekdays:
# 15 16 * * 1-5 /path/to/momentum-scanner/run_daily.sh
cd "$(dirname "$0")" && mkdir -p results && python3 scanner.py >> results/scan_log.txt 2>&1
