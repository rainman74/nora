# Verifies stop/start path ownership for both real-directory and junction installs.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'scripts\nora_path_guard.ps1')
$base = Join-Path $PSScriptRoot '.tmp\nora-path-guard-test'
if (Test-Path -LiteralPath $base) { Remove-Item -LiteralPath $base -Recurse -Force }

$real = Join-Path $base 'real'
New-Item -ItemType Directory -Force -Path (Join-Path $real 'venv\Scripts'), (Join-Path $real 'server\whisper') | Out-Null
$realPrefixes = @(Get-NoraInstallPrefixes -Root $real)
$realVenv = Join-Path $real 'venv\Scripts\pythonw.exe'
$realWhisper = Join-Path $real 'server\whisper\whisper-server.exe'
if (-not (Test-NoraExecutable -Exe $realVenv -Prefixes $realPrefixes)) { throw 'real layout: own venv rejected' }
if (-not (Test-NoraExecutable -Exe $realWhisper -Prefixes $realPrefixes)) { throw 'real layout: own whisper rejected' }
if (Test-NoraExecutable -Exe 'D:\other\pythonw.exe' -Prefixes $realPrefixes) { throw 'real layout: foreign path accepted' }

$target = Join-Path $base 'programdata-nora\server'
New-Item -ItemType Directory -Force -Path (Join-Path $target 'whisper') | Out-Null
$linked = Join-Path $base 'linked'
New-Item -ItemType Directory -Force -Path $linked | Out-Null
New-Item -ItemType Junction -Path (Join-Path $linked 'server') -Target $target | Out-Null
$linkedPrefixes = @(Get-NoraInstallPrefixes -Root $linked)
$targetWhisper = Join-Path $target 'whisper\whisper-server.exe'
$viaLink = Join-Path $linked 'server\whisper\whisper-server.exe'
if (-not (Test-NoraExecutable -Exe $targetWhisper -Prefixes $linkedPrefixes)) { throw 'junction layout: target exe rejected' }
if (-not (Test-NoraExecutable -Exe $viaLink -Prefixes $linkedPrefixes)) { throw 'junction layout: linked exe rejected' }
if (Test-NoraExecutable -Exe 'C:\Windows\System32\notepad.exe' -Prefixes $linkedPrefixes) { throw 'junction layout: foreign path accepted' }

Write-Host 'path guard passed for real-directory and junction installations'
