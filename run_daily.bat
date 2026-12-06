@echo off
REM Daily shorts run (for Windows Task Scheduler). Logs: logs\YYYY-MM-DD.log
cd /d "%~dp0"
if not exist logs mkdir logs
set PYTHONIOENCODING=utf-8
python main.py >> logs\scheduler.log 2>&1
