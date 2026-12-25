@echo off
setlocal
cd /d "%~dp0"
set "PIDFILE=%~dp0data\noor-auto-watcher.pid"
if exist "%PIDFILE%" (
 set /p PID=<"%PIDFILE%"
 powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Stop-Process -Id %PID% -Force -ErrorAction Stop; Write-Host 'NOOR POS auto-update watcher stopped.' } catch { Write-Host 'Watcher was already stopped.' }"
 del "%PIDFILE%" >nul 2>nul
)
set "PIDFILE=%~dp0data\noor-desktop-server.pid"
if exist "%PIDFILE%" (
 set /p PID=<"%PIDFILE%"
 powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Stop-Process -Id %PID% -Force -ErrorAction Stop } catch {}"
 del "%PIDFILE%" >nul 2>nul
)
echo NOOR POS desktop server stopped.
pause
