$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. (Join-Path $PSScriptRoot 'nora_path_guard.ps1')
$installPrefixes = @(Get-NoraInstallPrefixes -Root $root)
$cfgPath = Join-Path $root 'config\nora.json'
$url = 'http://127.0.0.1:8800'
try {
    $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
    $prof = $cfg.video.engine.profiles.'avtr1-optimized'
    if ($prof.url) { $url = ([string]$prof.url).TrimEnd('/') }
} catch { }
$port = 8800
try { $port = ([uri]$url).Port } catch { }

function Stop-NativeBridgePid([int]$processId) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$processId" -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }
    $exe = [string]$proc.ExecutablePath
    $cmd = [string]$proc.CommandLine
    if (-not (Test-NoraExecutable -Exe $exe -Prefixes $installPrefixes)) { return $false }
    if ($cmd -notmatch 'avtr1_optimized_bridge[\\/]server\.py') { return $false }
    Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    return $true
}

$pidFile = Join-Path $root 'logs\avtr1_optimized_bridge.pid'
$stopped = $false
if (Test-Path -LiteralPath $pidFile) {
    $pidText = (Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    $bridgePid = 0
    if ([int]::TryParse(([string]$pidText).Trim(), [ref]$bridgePid) -and $bridgePid -gt 0) {
        $stopped = Stop-NativeBridgePid $bridgePid
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}

if (-not $stopped) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
        $ownerPid = [int]$conn.OwningProcess
        if (Stop-NativeBridgePid $ownerPid) {
            Write-Host "[AVTR-1-optimized] Stopped native bridge (PID $ownerPid)."
            exit 0
        }
    }
    Write-Host "[AVTR-1-optimized] No native bridge running on port $port."
    exit 0
}
Write-Host "[AVTR-1-optimized] Stopped native bridge."
exit 0
