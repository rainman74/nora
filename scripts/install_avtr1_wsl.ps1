$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$distro = 'Ubuntu'
try {
    $cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $root 'config\nora.json') | ConvertFrom-Json
    $prof = $cfg.video.engine.profiles.avtr1
    if ($prof.wsl_distro) { $distro = [string]$prof.wsl_distro }
} catch { }
if ($root.Length -lt 3 -or $root.Substring(1,1) -ne ':') {
    Write-Host "[AVTR-1] Nora path is not on a Windows drive: $root"
    exit 1
}
$drive = $root.Substring(0,1).ToLowerInvariant()
$rest = $root.Substring(2).TrimStart('\','/').Replace('\','/')
$wslRoot = "/mnt/$drive/$rest"
$argsList = @()
if ($args -contains '--dry-run') { $argsList += '--dry-run' }
$hadToken = [bool]$env:HF_TOKEN
$oldWslEnv = $env:WSLENV
if ($hadToken) {
    $env:WSLENV = (($oldWslEnv -split ':' | Where-Object { $_ -and $_ -ne 'HF_TOKEN' }) + 'HF_TOKEN') -join ':'
}
try {
    & wsl.exe -d $distro -- bash "$wslRoot/server/avtr1_bridge/install_wsl.sh" $wslRoot @argsList
    $code = $LASTEXITCODE
} finally {
    if ($hadToken) { $env:WSLENV = $oldWslEnv }
}
if ($code -ne 0) {
    Write-Host "[AVTR-1] installation failed with exit code $code"
    exit $code
}
