@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run the top-level INSTALL_NOOR_POS.bat first to create the private Python environment.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Dependency setup failed. Check your internet connection and Python installation.
  pause
  exit /b 1
)
echo NOOR POS dependencies are ready.
pause
