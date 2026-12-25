@echo off
setlocal
net session >nul 2>&1
if not "%errorlevel%"=="0" (
 echo Requesting administrator permission to add the NOOR POS LAN firewall rule...
 powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
 exit /b
)
netsh advfirewall firewall delete rule name="NOOR POS LAN 5001" >nul 2>nul
netsh advfirewall firewall add rule name="NOOR POS LAN 5001" dir=in action=allow protocol=TCP localport=5001 remoteip=LocalSubnet profile=any enable=yes
if errorlevel 1 (
 echo Could not add the Windows Firewall rule. Run this file as Administrator.
 pause
 exit /b 1
)
echo.
echo Firewall rule added for TCP 5001 from LOCAL NETWORK DEVICES only.
echo Now double-click SHOW_NOOR_POS_LAN_ADDRESS.bat and use the URL shown.
echo Make sure the NOOR POS desktop shortcut is running on this PC.
pause
