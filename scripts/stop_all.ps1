$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$patterns = @(
    'nora\server\app.py',
    'nora\server\lipsync_worker.py',
    'nora\server\sadtalker_worker.py',
    'server\app.py',
    'server\lipsync_worker.py',
    'server\sadtalker_worker.py',
    'server\latentsync_worker.py',
    'sadtalker\src\inference.py'
)
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
    $cmd = $_.CommandLine
    $cmd -and ($patterns | Where-Object { $cmd -like "*$_*" })
}
foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
Get-CimInstance Win32_Process -Filter "Name='whisper-server.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.ExecutablePath -like '*\nora\server\whisper\*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($port in 8765, 8443, 8790, 8792, 8794, 8796) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $pid2 = ($conn | Select-Object -First 1).OwningProcess
        Stop-Process -Id $pid2 -Force -ErrorAction SilentlyContinue
    }
}
Remove-Item (Join-Path $root 'logs\sadtalker.pid') -ErrorAction SilentlyContinue
Write-Host '[Nora] stopped.'
