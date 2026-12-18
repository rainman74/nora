$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cfgPath = Join-Path $root 'config\nora.json'
$url = 'http://127.0.0.1:8799'
try {
    $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
    $prof = $cfg.video.engine.profiles.'avtr1-win'
    if ($prof.url) { $url = ([string]$prof.url).TrimEnd('/') }
} catch { }
$port = 8799
try { $port = ([uri]$url).Port } catch { }

function Test-Bridge {
    try {
        $r = Invoke-WebRequest -Uri ($url + '/health') -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

if (Test-Bridge) {
    Write-Host "[AVTR-1-win] Already running at $url"
    exit 0
}

# The native bridge is exclusive: do not leave a loaded WSL bridge on the GPU.
$wslStop = Join-Path $PSScriptRoot 'stop_wsl.ps1'
if (Test-Path -LiteralPath $wslStop) {
    try { & $wslStop } catch { }
}

$python = Join-Path $root 'venv\Scripts\python.exe'
$bridge = Join-Path $root 'server\avtr1_bridge\server.py'
if (-not (Test-Path -LiteralPath $python)) { Write-Host "[AVTR-1-win] Shared venv missing: $python"; exit 1 }
if (-not (Test-Path -LiteralPath $bridge)) { Write-Host "[AVTR-1-win] Bridge script missing: $bridge"; exit 1 }
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$outLog = Join-Path $logs 'avtr1_win_bridge.out'
$errLog = Join-Path $logs 'avtr1_win_bridge.err'
$pidFile = Join-Path $logs 'avtr1_win_bridge.pid'

$env:AVTR1_BRIDGE_PORT = [string]$port
$env:AVTR1_ENGINE_BUNDLE = 'sm86'
$proc = Start-Process -FilePath $python -ArgumentList @('-u', $bridge) -WorkingDirectory $root `
    -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog -PassThru
Set-Content -Encoding ascii -LiteralPath $pidFile -Value $proc.Id

$deadline = (Get-Date).AddSeconds(180)
while ((Get-Date) -lt $deadline) {
    if (Test-Bridge) {
        Write-Host "[AVTR-1-win] Bridge ready at $url"
        exit 0
    }
    if ($proc.HasExited) {
        Write-Host "[AVTR-1-win] Bridge exited with code $($proc.ExitCode) (logs\avtr1_win_bridge.err)"
        exit 1
    }
    Start-Sleep -Milliseconds 750
}
Write-Host "[AVTR-1-win] Bridge did not become ready at $url (logs\avtr1_win_bridge.out/.err)"
exit 1
