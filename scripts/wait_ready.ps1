$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$targets = @(
    @{ Name = 'Worker (8790)'; Url = 'http://127.0.0.1:8790/health' },
    @{ Name = 'Server (8765/8443)'; Url = 'http://127.0.0.1:8765/api/health' }
)
try {
    $cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $root 'config\nora.json') | ConvertFrom-Json
    if ($cfg.video.engine.profiles.sadtalker.prewarm) {
        $targets += @{ Name = 'SadTalker (8792)'; Url = 'http://127.0.0.1:8792/health' }
    }
    if ($cfg.video.engine.profiles.latentsync.prewarm) {
        $targets += @{ Name = 'LatentSync (8794)'; Url = 'http://127.0.0.1:8794/health' }
    }
} catch { }
$deadline = (Get-Date).AddSeconds(600)
$pending = @($targets)
while ($pending.Count -gt 0 -and (Get-Date) -lt $deadline) {
    $still = @()
    foreach ($t in $pending) {
        try {
            $r = Invoke-WebRequest -Uri $t.Url -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop
            if ($r.StatusCode -ne 200) { $still += $t }
        } catch {
            $still += $t
        }
    }
    $pending = $still
    if ($pending.Count -gt 0) { Start-Sleep -Milliseconds 1000 }
}
if ($pending.Count -eq 0) {
    Write-Host '[Nora] All workers fully started.'
    exit 0
}
$names = ($pending | ForEach-Object { $_.Name }) -join ', '
Write-Host "[Nora] Not ready: $names (Timeout, Logs in logs\*.out/.err)"
exit 1
