$ErrorActionPreference = "Continue"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Port = 5001
$Url = "http://127.0.0.1:$Port"
$DataDir = Join-Path $AppDir "data"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$PidFile = Join-Path $DataDir "noor-desktop-server.pid"
$Log = Join-Path $DataDir "auto-update.log"
$Stdout = Join-Path $DataDir "desktop-server.log"
$Stderr = Join-Path $DataDir "desktop-server-error.log"
$script:Server = $null

function Write-Log($message) {
    Add-Content -Path $Log -Value ("{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $message)
}
function Get-Snapshot {
    $rows = Get-ChildItem -LiteralPath $AppDir -Recurse -File -ErrorAction SilentlyContinue |
      Where-Object {
        $_.FullName -notmatch '[\\/]data[\\/]|[\\/]__pycache__[\\/]|[\\/]\.git[\\/]|[\\/]venv[\\/]|[\\/]\.venv[\\/]|[\\/]node_modules[\\/]' -and
        $_.Extension.ToLower() -in @('.py','.html','.htm','.css','.js','.json','.txt','.svg','.png','.jpg','.jpeg','.webp','.ico')
      } |
      Sort-Object FullName |
      ForEach-Object { "{0}|{1}|{2}" -f $_.FullName,$_.Length,$_.LastWriteTimeUtc.Ticks }
    return ($rows -join "`n")
}
function Start-Server {
    $venvPython = Join-Path $AppDir ".venv\Scripts\python.exe"
    if (Test-Path -LiteralPath $venvPython) {
        $python = $venvPython
        $args = @("app.py")
    } else {
        $python = (Get-Command py.exe -ErrorAction SilentlyContinue).Source
        $args = @("-3", "app.py")
        if (!$python) {
            $python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
            $args = @("app.py")
        }
    }
    if (!$python) { Write-Log "ERROR: Python was not found. Run INSTALL_NOOR_POS.bat and install Python 3.10+ with Add Python to PATH."; return $false }
    $env:NOOR_HOST = "0.0.0.0"
    $env:NOOR_PORT = "$Port"
    try {
        $argLine = ($args | ForEach-Object { '"' + $_.Replace('"','\"') + '"' }) -join ' '
        $script:Server = Start-Process -FilePath $python -ArgumentList $argLine -WorkingDirectory $AppDir -WindowStyle Hidden -PassThru -RedirectStandardOutput $Stdout -RedirectStandardError $Stderr
        Set-Content -Path $PidFile -Value $script:Server.Id
        for ($i=0; $i -lt 35; $i++) {
            Start-Sleep -Milliseconds 500
            if ($script:Server.HasExited) { Write-Log "Server exited during startup. See desktop-server-error.log."; return $false }
            try {
                $r=Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 1
                if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { Write-Log "Server running (PID $($script:Server.Id))."; return $true }
            } catch {}
        }
        Write-Log "ERROR: server startup timed out."
        return $false
    } catch { Write-Log "ERROR starting server: $_"; return $false }
}
function Stop-Server {
    if ($script:Server -and !$script:Server.HasExited) {
        Stop-Process -Id $script:Server.Id -Force -ErrorAction SilentlyContinue
        try { Wait-Process -Id $script:Server.Id -Timeout 5 -ErrorAction SilentlyContinue } catch {}
    }
    $script:Server=$null
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

Write-Log "Auto-update watcher started. Watching source, templates and static assets. LAN server will listen on all network interfaces, port $Port."
$last = Get-Snapshot
if (!(Start-Server)) { Write-Log "Initial startup failed; watcher will keep trying." }
while ($true) {
    Start-Sleep -Seconds 2
    $now = Get-Snapshot
    if ($now -ne $last) {
        Write-Log "Detected added, changed or removed app files. Restarting NOOR POS..."
        $last = $now
        Stop-Server
        Start-Sleep -Milliseconds 700
        if (!(Start-Server)) { Write-Log "Restart failed. It will retry when another file change is detected or the watcher is restarted." }
        # Browser remains connected to the same local URL. Refresh the NOOR POS window after the restart.
    } elseif (!$script:Server -or $script:Server.HasExited) {
        Write-Log "Server process stopped unexpectedly; attempting restart."
        Start-Server | Out-Null
    }
}
