$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cfgPath = Join-Path $root 'config\nora.json'
$distro = 'Ubuntu'
try {
    $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
    $prof = $cfg.video.engine.profiles.avtr1
    if ($prof.wsl_distro) { $distro = [string]$prof.wsl_distro }
} catch { }
try {
    if ($root.Length -lt 3 -or $root.Substring(1,1) -ne ':') { throw "Nora path is not on a Windows drive: $root" }
    $drive = $root.Substring(0,1).ToLowerInvariant()
    $rest = $root.Substring(2).TrimStart('\','/').Replace('\','/')
    $wslRoot = "/mnt/$drive/$rest"
    $stopper = "$wslRoot/server/avtr1_bridge/stop_bridge.sh"
    & wsl.exe -d $distro -- bash $stopper $wslRoot
    if ($LASTEXITCODE -ne 0) { throw "bridge stop script failed with exit code $LASTEXITCODE" }
} catch {
    Write-Host "[AVTR-1] Stop skipped: $_"
}
exit 0
