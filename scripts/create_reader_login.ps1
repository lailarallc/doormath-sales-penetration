# Creates Door Math's read-only login. Opens a Fly proxy, runs the Python script, closes it.
#   powershell -ExecutionPolicy Bypass -File scripts\create_reader_login.ps1 [-BackupOnly]
param(
    [switch]$BackupOnly,
    [string]$Platform = "C:\Users\mssha\projects\active datasources\cinderhaven-data-platform"
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$port = 15434
foreach ($tool in 'flyctl', 'git', 'python', 'docker') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Write-Host "Missing $tool. Nothing changed."; exit 1 }
}
cmd /c "docker info >nul 2>&1"
if ($LASTEXITCODE -ne 0) { Write-Host "Docker is not running. Start Docker Desktop first. Nothing changed."; exit 1 }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port $port is already in use, maybe by another session. Nothing changed."; exit 1
}
$proxy = Start-Process flyctl -ArgumentList "proxy $($port):5432 -a cinderhaven-db" -PassThru -WindowStyle Hidden
$code = 1
try {
    $open = $false
    for ($i = 0; $i -lt 30 -and -not $open; $i++) {
        Start-Sleep -Seconds 1
        try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', $port); $c.Close(); $open = $true } catch { }
    }
    if (-not $open) { throw "The Fly proxy did not open." }
    $env:ALLOW_PROD_DB = '1'
    $extra = @(); if ($BackupOnly) { $extra = @('--backup-only') }
    python scripts\create_reader_login.py --platform $Platform --port $port @extra
    $code = $LASTEXITCODE
}
catch { Write-Host $_.Exception.Message }
finally {
    Remove-Item Env:ALLOW_PROD_DB -ErrorAction SilentlyContinue
    # flyctl can hand the port to a child process, so stop the process that holds the port too.
    # The port was free when this script started; only a flyctl process is ever stopped.
    $ids = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess)
    foreach ($id in $ids) {
        $owner = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($owner -and $owner.ProcessName -eq 'flyctl') { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    }
    if ($proxy -and -not $proxy.HasExited) { Stop-Process -Id $proxy.Id -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        Write-Host "The Fly proxy is STILL OPEN on port $port."
    } else { Write-Host "Fly proxy closed." }
}
exit $code
