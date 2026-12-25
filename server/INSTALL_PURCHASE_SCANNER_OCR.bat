@echo off
setlocal
cd /d "%~dp0"
echo Installing NOOR POS local document-reading Python packages...
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo Python package installation failed. Check Python and internet connection.
  pause
  exit /b 1
)
where tesseract >nul 2>nul
if errorlevel 1 (
  if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" (
    set "PATH=%ProgramFiles%\Tesseract-OCR;%PATH%"
  ) else (
    echo.
    echo Tesseract OCR application is not installed or not on PATH.
    echo Install the Windows Tesseract OCR application, then restart NOOR POS.
    echo The app can still read text-based PDFs and accept manual entries.
  )
) else (
  echo Tesseract OCR found.
)
echo.
echo Setup step finished. Restart NOOR POS before scanning.
pause
