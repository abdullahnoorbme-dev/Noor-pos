@echo off
setlocal
title NOOR POS - LAN Connection Check
echo.
echo ================ NOOR POS LAN CHECK ================
echo Addresses to use from another device on the SAME Wi-Fi:
powershell -NoProfile -ExecutionPolicy Bypass -Command "$a=Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.InterfaceAlias -notmatch 'Loopback'}; if(!$a){Write-Host 'No IPv4 address found. Check that Wi-Fi is connected.' -ForegroundColor Red}; $a | Sort-Object InterfaceIndex | ForEach-Object {Write-Host ('  ' + $_.InterfaceAlias + ': http://' + $_.IPAddress + ':5001') -ForegroundColor Green}"
echo.
echo Checking port 5001:
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c=Get-NetTCPConnection -State Listen -LocalPort 5001 -ErrorAction SilentlyContinue; if($c){$c | Format-Table LocalAddress,LocalPort,OwningProcess -AutoSize; Write-Host 'NOOR POS is listening on port 5001.' -ForegroundColor Green}else{Write-Host 'NO SERVER FOUND on port 5001. Start NOOR POS from the desktop shortcut.' -ForegroundColor Red}"
echo.
echo If another device cannot connect, run ALLOW_NOOR_POS_LAN.bat as Administrator.
echo Do not use 127.0.0.1 from a phone. Use the IPv4 address shown above.
echo.
pause
