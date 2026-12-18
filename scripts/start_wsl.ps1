$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cfgPath = Join-Path $root 'config\nora.json'
$distro = 'Ubuntu'
$url = 'http://127.0.0.1:8798'
try {
    $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
    $prof = $cfg.video.engine.profiles.avtr1
    if ($prof.wsl_distro) { $distro = [string]$prof.wsl_distro }
    if ($prof.url) { $url = ([string]$prof.url).TrimEnd('/') }
} catch { }

function Test-Bridge {
    try {
        $r = Invoke-WebRequest -Uri ($url + '/health') -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

if (Test-Bridge) {
    Write-Host "[AVTR-1] Already running at $url"
    exit 0
}

# Ensure the native bridge is not left holding VRAM when the WSL engine is active.
$nativeStop = Join-Path $PSScriptRoot 'stop_avtr1_win.ps1'
if (Test-Path -LiteralPath $nativeStop) {
    try { & $nativeStop } catch { }
}

try {
    if ($root.Length -lt 3 -or $root.Substring(1,1) -ne ':') { throw "Nora path is not on a Windows drive: $root" }
    $drive = $root.Substring(0,1).ToLowerInvariant()
    $rest = $root.Substring(2).TrimStart('\','/').Replace('\','/')
    $wslRoot = "/mnt/$drive/$rest"
    $starter = "$wslRoot/server/avtr1_bridge/start_bridge.sh"
    & wsl.exe -d $distro -- bash $starter $wslRoot
    if ($LASTEXITCODE -ne 0) { throw "bridge start script failed with exit code $LASTEXITCODE" }
} catch {
    Write-Host "[AVTR-1] Start failed: $_"
    exit 1
}

$deadline = (Get-Date).AddSeconds(180)
while ((Get-Date) -lt $deadline) {
    if (Test-Bridge) {
        Write-Host "[AVTR-1] Bridge ready at $url"
        exit 0
    }
    Start-Sleep -Milliseconds 750
}
Write-Host "[AVTR-1] Bridge did not become ready at $url (logs\avtr1_bridge.out)"
exit 1
