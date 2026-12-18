# Requires PowerShell; creates a temporary Nora-like tree under tests\.tmp and
# mocks the Windows installer calls. It never runs the real installer, never
# calls real WSL and never changes files outside tests\.tmp.
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$tempRoot = Join-Path $PSScriptRoot '.tmp\avtr1-installer-harness'
$fakeNora = Join-Path $tempRoot 'nora'
$fakeBin = Join-Path $tempRoot 'fakebin'
$logPath = Join-Path $tempRoot 'test_log.txt'

if (Test-Path -LiteralPath $tempRoot) {
    Remove-Item -LiteralPath $tempRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path (Join-Path $fakeNora 'scripts'), (Join-Path $fakeNora 'config'), (Join-Path $fakeNora 'server\avtr1_bridge'), $fakeBin | Out-Null

# Real installer scripts; everything else is a harmless stub.
Copy-Item -LiteralPath (Join-Path $repoRoot 'scripts\1st_install_all.cmd') -Destination (Join-Path $fakeNora 'scripts\1st_install_all.cmd')
Copy-Item -LiteralPath (Join-Path $repoRoot 'scripts\install_avtr1_wsl.cmd') -Destination (Join-Path $fakeNora 'scripts\install_avtr1_wsl.cmd')
Copy-Item -LiteralPath (Join-Path $repoRoot 'scripts\install_avtr1_wsl.ps1') -Destination (Join-Path $fakeNora 'scripts\install_avtr1_wsl.ps1')
Copy-Item -LiteralPath (Join-Path $repoRoot 'server\avtr1_bridge\install_wsl.sh') -Destination (Join-Path $fakeNora 'server\avtr1_bridge\install_wsl.sh')

foreach ($name in 'install_env', 'install_models', 'trust_ca', 'open_firewall') {
    "@echo off`r`necho FAKE_STEP $name`r`nexit /b 0`r`n" |
        Set-Content -Encoding ascii -LiteralPath (Join-Path $fakeNora "scripts\$name.cmd")
}
'{"video":{"engine":{"profiles":{"avtr1":{"wsl_distro":"Ubuntu"}}}}}' |
    Set-Content -Encoding utf8 -LiteralPath (Join-Path $fakeNora 'config\nora.json')

# Build a fake wsl.exe that records its arguments and always exits 0.
$fakeSource = Join-Path $fakeBin 'FakeWsl.cs'
$fakeExe = Join-Path $fakeBin 'wsl.exe'
@'
using System;
public class FakeWsl {
    public static int Main(string[] args) {
        Console.WriteLine("FAKE_WSL: " + string.Join(" ", args));
        return 0;
    }
}
'@ | Set-Content -Encoding utf8 -LiteralPath $fakeSource
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found for the fake wsl.exe: $csc" }
& $csc /nologo "/out:$fakeExe" $fakeSource | Out-Null
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $fakeExe)) { throw 'Failed to build fake wsl.exe' }

$oldPath = $env:PATH
$oldLocation = Get-Location
$lines = [System.Collections.Generic.List[string]]::new()
$failures = [System.Collections.Generic.List[string]]::new()

function Invoke-MockInstaller([string]$Arguments) {
    Push-Location $fakeNora
    try {
        $text = & cmd.exe /d /c "scripts\1st_install_all.cmd $Arguments" 2>&1 |
            ForEach-Object { $_.ToString() }
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    return [pscustomobject]@{ ExitCode = $code; Text = ($text -join "`n") }
}

function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { $failures.Add($Message) }
}

try {
    $env:PATH = "$fakeBin;$oldPath"
    $help = Invoke-MockInstaller '--help'
    $lines.Add('=== help --help ==='); $lines.Add($help.Text); $lines.Add("exit=$($help.ExitCode)")
    Check ($help.ExitCode -eq 0) 'help exit code was not 0'
    Check ($help.Text -match 'Usage: scripts\\1st_install_all\.cmd') 'help usage missing'
    Check ($help.Text -match 'avtr1') 'help missing avtr1 option'

    $h = Invoke-MockInstaller '-h'
    $lines.Add('=== help -h ==='); $lines.Add($h.Text); $lines.Add("exit=$($h.ExitCode)")
    Check ($h.ExitCode -eq 0) '-h exit code was not 0'
    Check ($h.Text -match 'Usage: scripts\\1st_install_all\.cmd') '-h usage missing'

    $dry = Invoke-MockInstaller 'avtr1 --dry-run'
    $lines.Add('=== dry-run avtr1 ==='); $lines.Add($dry.Text); $lines.Add("exit=$($dry.ExitCode)")
    Check ($dry.ExitCode -eq 0) 'avtr1 dry-run exit code was not 0'
    Check ($dry.Text -match 'DRY RUN complete') 'avtr1 dry-run completion message missing'
    Check ($dry.Text -match 'install_avtr1_wsl\.cmd') 'avtr1 dry-run did not show optional step'

    $dryWin = Invoke-MockInstaller 'avtr1-win --dry-run'
    $lines.Add('=== dry-run avtr1-win ==='); $lines.Add($dryWin.Text); $lines.Add("exit=$($dryWin.ExitCode)")
    Check ($dryWin.ExitCode -eq 0) 'avtr1-win dry-run exit code was not 0'
    Check ($dryWin.Text -match 'DRY RUN complete') 'avtr1-win dry-run completion message missing'
    Check ($dryWin.Text -match 'install_avtr1_win\.cmd') 'avtr1-win dry-run did not show native optional step'

    $plainDry = Invoke-MockInstaller '--dry-run'
    $lines.Add('=== dry-run without avtr1 ==='); $lines.Add($plainDry.Text); $lines.Add("exit=$($plainDry.ExitCode)")
    Check ($plainDry.ExitCode -eq 0) 'plain dry-run exit code was not 0'
    Check ($plainDry.Text -notmatch 'install_avtr1_wsl\.cmd') 'plain dry-run unexpectedly showed optional step'

    $full = Invoke-MockInstaller 'avtr1'
    $lines.Add('=== full mocked avtr1 install ==='); $lines.Add($full.Text); $lines.Add("exit=$($full.ExitCode)")
    Check ($full.ExitCode -eq 0) 'mocked full install exit code was not 0'
    Check ($full.Text -match 'FAKE_STEP install_env') 'stub install_env was not called'
    Check ($full.Text -match 'FAKE_STEP install_models') 'stub install_models was not called'
    Check ($full.Text -match 'FAKE_STEP trust_ca') 'stub trust_ca was not called'
    Check ($full.Text -match 'FAKE_STEP open_firewall') 'stub open_firewall was not called'
    Check ($full.Text -match 'FAKE_WSL: -d Ubuntu -- bash') 'fake wsl.exe was not called with the expected command'
    Check ($full.Text -match 'install_wsl\.sh') 'fake wsl.exe call missing install_wsl.sh'
    Check ($full.Text -match 'First installation complete') 'installer did not reach its completion message'
} finally {
    Set-Location $oldLocation
    $env:PATH = $oldPath
}

$lines | Set-Content -Encoding utf8 -LiteralPath $logPath
Get-Content -LiteralPath $logPath | Select-Object -Last 70

if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ }
    exit 1
}
Write-Host 'AVTR-1 installer mock tests passed (no real WSL or system changes).'
