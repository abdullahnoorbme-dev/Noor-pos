@echo off
setlocal
cd /d "%~dp0"
set "APPDIR=%~dp0"
if not exist "%APPDIR%NOOR_POS_Launcher.vbs" (
  echo Missing NOOR_POS_Launcher.vbs. Re-extract the complete package.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$desktop=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($desktop+'\NOOR POS.lnk'); $s.TargetPath=$env:SystemRoot+'\System32\wscript.exe'; $s.Arguments='""'+$env:APPDIR+'NOOR_POS_Launcher.vbs""'; $s.WorkingDirectory=$env:APPDIR; if(Test-Path ($env:APPDIR+'app.ico')){$s.IconLocation=$env:APPDIR+'app.ico'}; $s.Description='Start NOOR POS and its local/LAN server'; $s.Save()"
if errorlevel 1 (
 echo Could not create shortcut.
 pause
 exit /b 1
)
echo Desktop shortcut recreated. Double-click NOOR POS on your desktop.
pause
