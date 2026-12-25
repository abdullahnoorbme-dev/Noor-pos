$ErrorActionPreference = "Stop"
$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Url = "http://127.0.0.1:5001"
$Watcher = Join-Path $AppDir "NOOR_POS_AutoUpdate_Watcher.ps1"
$DataDir = Join-Path $AppDir "data"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$Log = Join-Path $DataDir "desktop-launcher.log"
$WatcherPidFile = Join-Path $DataDir "noor-auto-watcher.pid"

function Log($m) {
    Add-Content -LiteralPath $Log -Value ("{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m)
}
function Open-NoorWindow {
    $edgePaths = @(
      "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
      "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
    )
    $chromePaths = @(
      "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
      "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"
    )
    $browser = $null
    foreach ($p in ($edgePaths + $chromePaths)) { if ($p -and (Test-Path -LiteralPath $p)) { $browser=$p; break } }
    if ($browser) { Start-Process -FilePath $browser -ArgumentList ('--app="' + $Url + '"') }
    else { Start-Process $Url }
}
try {
    Log "Launcher started from $AppDir"
    if (!(Test-Path -LiteralPath $Watcher)) { throw "Watcher file is missing: $Watcher" }

    $watcherRunning = $false
    if (Test-Path -LiteralPath $WatcherPidFile) {
        try {
            $wpid = [int](Get-Content -LiteralPath $WatcherPidFile -Raw)
            $p = Get-CimInstance Win32_Process -Filter "ProcessId=$wpid" -ErrorAction Stop
            if ($p -and $p.CommandLine -like "*NOOR_POS_AutoUpdate_Watcher.ps1*") { $watcherRunning=$true }
        } catch {}
    }
    if (!$watcherRunning) {
        $argLine = '-NoLogo -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Watcher + '"'
        $w = Start-Process -FilePath "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -ArgumentList $argLine -WorkingDirectory $AppDir -WindowStyle Hidden -PassThru
        Set-Content -LiteralPath $WatcherPidFile -Value $w.Id
        Log "Started watcher PID $($w.Id)"
    } else { Log "Watcher already running" }

    $ready = $false
    for ($i=0; $i -lt 90; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) { $ready=$true; break }
        } catch {}
    }
    if (!$ready) {
        Log "Server did not become ready. See auto-update.log and desktop-server-error.log."
        $msg = "NOOR POS could not start. Open this folder's data subfolder and send desktop-launcher.log, auto-update.log and desktop-server-error.log."
        Add-Type -AssemblyName PresentationFramework
        [System.Windows.MessageBox]::Show($msg,"NOOR POS startup error") | Out-Null
        exit 1
    }
    Log "Server is ready; opening browser."
    Open-NoorWindow
} catch {
    Log ("FATAL: " + $_.Exception.Message)
    try {
      Add-Type -AssemblyName PresentationFramework
      [System.Windows.MessageBox]::Show(("NOOR POS launcher error:`n" + $_.Exception.Message + "`n`nSee data\desktop-launcher.log."),"NOOR POS") | Out-Null
    } catch {}
    exit 1
}
