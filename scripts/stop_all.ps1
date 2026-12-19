$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$rootPrefix = $root.TrimEnd('\') + '\'
$installPrefixes = @($rootPrefix)
Get-ChildItem -LiteralPath $root -Force -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.LinkType -eq 'Junction' -and $_.Target } |
    ForEach-Object {
        foreach ($target in @($_.Target)) {
            if (-not $target) { continue }
            $prefix = ([string]$target).TrimEnd('\') + '\'
            if ($installPrefixes -notcontains $prefix) { $installPrefixes += $prefix }
        }
    }
function Test-NoraExecutable([string]$exe) {
    if (-not $exe) { return $false }
    foreach ($prefix in $installPrefixes) {
        if ($exe.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}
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
    $exe -and (Test-NoraExecutable $exe) -and
        $cmd -and ($patterns | Where-Object { $cmd.IndexOf($_, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
}
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
Get-CimInstance Win32_Process -Filter "Name='whisper-server.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -and (Test-NoraExecutable ([string]$_.ExecutablePath)) } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($port in 8765, 8443, 8790, 8792, 8796) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $pid2 = ($conn | Select-Object -First 1).OwningProcess
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$pid2" -ErrorAction SilentlyContinue
        $exe = [string]$proc.ExecutablePath
        if ($exe -and (Test-NoraExecutable $exe)) {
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
Write-Host '[Nora] stopped.'
