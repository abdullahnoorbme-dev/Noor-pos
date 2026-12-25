@echo off
setlocal
cd /d "%~dp0"
title NOOR POS - Manual LAN Server
if not exist ".venv\Scripts\python.exe" (
 echo Run the top-level INSTALL_NOOR_POS.bat first.
 pause
 exit /b 1
)
set "NOOR_HOST=0.0.0.0"
set "NOOR_PORT=5001"
echo Starting NOOR POS on port 5001. Keep this window open.
echo Local URL: http://127.0.0.1:5001
".venv\Scripts\python.exe" app.py
pause
