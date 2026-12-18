$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$targets = @(
    @{ Name = 'Server (8765/8443)'; Url = 'http://127.0.0.1:8765/api/health' }
)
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
    Write-Host '[Nora] Server started (Video default; lipsync is started on demand when Video is turned off).'
    exit 0
}
$names = ($pending | ForEach-Object { $_.Name }) -join ', '
Write-Host "[Nora] Not ready: $names (Timeout, Logs in logs\*.out/.err)"
exit 1
