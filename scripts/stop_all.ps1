$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
. (Join-Path $PSScriptRoot 'nora_path_guard.ps1')
$installPrefixes = @(Get-NoraInstallPrefixes -Root $root)
$patterns = @(
    (Join-Path $root 'server\app.py'),
    (Join-Path $root 'server\lipsync_worker.py'),
    (Join-Path $root 'server\sadtalker_worker.py'),
    (Join-Path $root 'server\piper_worker.py'),
    (Join-Path $root 'models\sadtalker\src\inference.py')
)
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
    $exe = [string]$_.ExecutablePath
    $cmd = [string]$_.CommandLine
    $exe -and (Test-NoraExecutable -Exe $exe -Prefixes $installPrefixes) -and
        $cmd -and ($patterns | Where-Object { $cmd.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
}
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
Get-CimInstance Win32_Process -Filter "Name='whisper-server.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and (Test-NoraExecutable -Exe ([string]$_.ExecutablePath) -Prefixes $installPrefixes) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($port in 8765, 8443, 8790, 8792, 8796) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $pid2 = ($conn | Select-Object -First 1).OwningProcess
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$pid2" -ErrorAction SilentlyContinue
        $exe = [string]$proc.ExecutablePath
        if ($exe -and (Test-NoraExecutable -Exe $exe -Prefixes $installPrefixes)) {
            Stop-Process -Id $pid2 -Force -ErrorAction SilentlyContinue
        } else {
            Write-Warning "[Nora] Port $port gehoert nicht zur Nora-Installation ($exe) - nicht beendet."
        }
    }
}
Remove-Item (Join-Path $root 'logs\sadtalker.pid') -ErrorAction SilentlyContinue
$wslStop = Join-Path $PSScriptRoot 'stop_wsl.ps1'
if (Test-Path $wslStop) {
    try { & $wslStop } catch { Write-Warning "[Nora] AVTR-1 WSL stop: $_" }
}
$nativeStop = Join-Path $PSScriptRoot 'stop_avtr1_win.ps1'
if (Test-Path $nativeStop) {
    try { & $nativeStop } catch { Write-Warning "[Nora] AVTR-1 native stop: $_" }
}
$optimizedStop = Join-Path $PSScriptRoot 'stop_avtr1_optimized.ps1'
if (Test-Path $optimizedStop) {
    try { & $optimizedStop } catch { Write-Warning "[Nora] AVTR-1 optimized stop: $_" }
}
Write-Host '[Nora] stopped.'
