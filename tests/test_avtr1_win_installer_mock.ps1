# Requires PowerShell; creates an isolated Nora-like tree under tests\.tmp.
# Runs the real avtr1-win installer scripts with fake python/uv executables and
# comments out the already-tested normal installer steps in a temporary copy.
# Nothing outside tests\.tmp is installed, launched or changed.
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$tempRoot = Join-Path $PSScriptRoot '.tmp\avtr1-win-installer-harness'
$fakeNora = Join-Path $tempRoot 'nora'
$fakeScripts = Join-Path $fakeNora 'scripts'
$fakeVenvScripts = Join-Path $fakeNora 'venv\Scripts'
$fakeBin = Join-Path $tempRoot 'bin'

if (Test-Path -LiteralPath $tempRoot) {
    Remove-Item -LiteralPath $tempRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $fakeScripts, $fakeNora, (Join-Path $fakeNora 'config'), ((Join-Path $fakeNora 'logs')), $fakeVenvScripts, $fakeBin | Out-Null

# Real installer scripts; the already-tested normal steps are commented out in
# the temporary copy of 1st_install_all.cmd below only.
foreach ($name in 'install_avtr1_win.ps1', 'install_avtr1_win.cmd', '1st_install_all.cmd') {
    Copy-Item -LiteralPath (Join-Path $repoRoot "scripts\$name") -Destination (Join-Path $fakeScripts $name)
}
$firstInstallPath = Join-Path $fakeScripts '1st_install_all.cmd'
$firstInstall = Get-Content -LiteralPath $firstInstallPath -Raw -Encoding UTF8
foreach ($name in 'install_env', 'install_models', 'trust_ca', 'open_firewall') {
    $pattern = '(?m)^call "%~dp0' + [regex]::Escape($name) + '\.cmd"\r?\nif errorlevel 1 goto :fail\r?\n'
    $firstInstall = [regex]::Replace($firstInstall, $pattern, "rem SKIP already tested: $name`r`n")
}
Set-Content -LiteralPath $firstInstallPath -Value $firstInstall -Encoding UTF8 -NoNewline

'{"video":{"engine":{"profile":"avtr1-win","profiles":{"avtr1-win":{"type":"avtr1-win","url":"http://127.0.0.1:8799"}}}}}' |
    Set-Content -Encoding utf8 -LiteralPath (Join-Path $fakeNora 'config\nora.json')
New-Item -ItemType Directory -Force -Path (Join-Path $fakeNora 'server\avtr-1-win\src\avtr1_renderer') | Out-Null
Set-Content -Encoding utf8 -LiteralPath (Join-Path $fakeNora 'server\avtr-1-win\src\avtr1_renderer\pipeline.py') -Value '# isolated fake marker'

$runtimeFiles = @(
    'artifacts\main\renderer_runtime_artifacts_cc\decoder_b5_fp16_pinned.engine',
    'artifacts\main\renderer_runtime_artifacts_cc\warp_network_b5_fp16.engine',
    'artifacts\main\renderer_runtime_artifacts_cc\modnet_b5_fp16.engine',
    'artifacts\main\renderer_runtime_artifacts_cc\stitch_network_b5_fp16.engine',
    'artifacts\main\speech2motion_runtime_artifacts_cc\avtr1_encode_fp16.engine',
    'artifacts\main\speech2motion_runtime_artifacts_cc\avtr1_decode_fp16.engine',
    'artifacts\main\speech2motion_runtime_artifacts_cc\hubert_lbs_fp16.engine',
    'artifacts\main\avtr1_normalizer.safetensors',
    'artifacts\main\renderer_runtime_artifacts\libgrid_sample_3d_plugin.dll'
)
foreach ($rel in $runtimeFiles) {
    $path = Join-Path $fakeNora "server\avtr-1-win\$rel"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $path) | Out-Null
    $bytes = New-Object byte[] 4096
    [IO.File]::WriteAllBytes($path, $bytes)
}

# Fake executables that only log their invocation.  The fake Python answers
# the helper check with "all present" and the pipeline load with its marker.
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "csc.exe not found for fake executables: $csc" }
$pythonSrc = Join-Path $fakeBin 'FakePython.cs'
$uvSrc = Join-Path $fakeBin 'FakeUv.cs'
@'
using System;
using System.IO;
public class FakePython {
    public static int Main(string[] args) {
        string log = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "python_calls.log");
        File.AppendAllText(log, string.Join(" ", args) + Environment.NewLine);
        string joined = string.Join(" ", args);
        if (joined.Contains("Pipeline")) Console.WriteLine("AVTR1_WINDOWS_PIPELINE_LOAD_OK");
        return 0;
    }
}
'@ | Set-Content -Encoding ascii -LiteralPath $pythonSrc
@'
using System;
using System.IO;
public class FakeUv {
    public static int Main(string[] args) {
        string log = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "uv_calls.log");
        File.AppendAllText(log, string.Join(" ", args) + Environment.NewLine);
        return 0;
    }
}
'@ | Set-Content -Encoding ascii -LiteralPath $uvSrc
$fakePython = Join-Path $fakeVenvScripts 'python.exe'
$fakeUv = Join-Path $fakeBin 'uv.exe'
& $csc /nologo "/out:$fakePython" $pythonSrc | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'fake python compile failed' }
& $csc /nologo "/out:$fakeUv" $uvSrc | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'fake uv compile failed' }

$oldUv = $env:NORA_UV
$env:NORA_UV = $fakeUv
$lines = [System.Collections.Generic.List[string]]::new()
$failures = [System.Collections.Generic.List[string]]::new()
function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { $failures.Add($Message) }
}
function Invoke-Harness([string]$Arguments) {
    Push-Location -LiteralPath $fakeNora
    try {
        $text = & cmd.exe /d /c "scripts\1st_install_all.cmd $Arguments" 2>&1 |
            ForEach-Object { $_.ToString() }
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    return [pscustomobject]@{ ExitCode = $code; Text = ($text -join "`n") }
}
try {
    $dry = Invoke-Harness 'avtr1-win --dry-run'
    $lines.Add('=== dry-run ==='); $lines.Add($dry.Text); $lines.Add("exit=$($dry.ExitCode)")
    Check ($dry.ExitCode -eq 0) 'dry-run exit code was not 0'
    Check ($dry.Text -match 'DRY RUN complete') 'dry-run completion missing'
    Check ($dry.Text -match 'install_avtr1_win\.cmd') 'dry-run missing native optional step'

    $full = Invoke-Harness 'avtr1-win'
    $lines.Add('=== full mocked install ==='); $lines.Add($full.Text); $lines.Add("exit=$($full.ExitCode)")
    Check ($full.ExitCode -eq 0) 'full mocked install exit code was not 0'
    Check ($full.Text -match 'Using repository-bundled AVTR-1-win') 'bundled source path not used'
    Check ($full.Text -match 'AVTR1_WINDOWS_PIPELINE_LOAD_OK') 'pipeline load validation marker missing'
    Check ($full.Text -match 'Installation complete\. Engine bundle: sm86') 'installer completion/sm86 bundle missing'
    Check ($full.Text -match 'Existing avtr1 WSL installation was not changed') 'WSL isolation message missing'

    $pythonLog = Join-Path $fakeVenvScripts 'python_calls.log'
    $uvLog = Join-Path $fakeBin 'uv_calls.log'
    $pythonCalls = if (Test-Path -LiteralPath $pythonLog) { Get-Content -LiteralPath $pythonLog -Raw } else { '' }
    $uvCalls = if (Test-Path -LiteralPath $uvLog) { Get-Content -LiteralPath $uvLog -Raw } else { '' }
    $lines.Add('=== fake python calls ==='); $lines.Add($pythonCalls)
    $lines.Add('=== fake uv calls ==='); $lines.Add($uvCalls)
    Check ($pythonCalls -match 'importlib\.util' -and $pythonCalls -match 'roma') 'helper package check did not run'
    Check ($pythonCalls -match 'Pipeline\.from_artifacts') 'pipeline load check did not run'
    Check ($uvCalls -match 'pip install') 'editable package install was not invoked'
    Check ($uvCalls -match [regex]::Escape((Join-Path $fakeVenvScripts 'python.exe'))) 'uv did not target the isolated fake venv'
    Check ($uvCalls -match [regex]::Escape((Join-Path $fakeNora 'server\avtr-1-win'))) 'uv editable target is not the isolated AVTR-1-win checkout'
    $realTarget = [regex]::Escape((Join-Path $repoRoot 'server\avtr-1-win'))
    Check ($uvCalls -notmatch $realTarget) 'uv call unexpectedly referenced the real AVTR-1-win checkout'
} finally {
    $env:NORA_UV = $oldUv
}
$lines | Set-Content -Encoding utf8 -LiteralPath (Join-Path $tempRoot 'test_log.txt')
Get-Content -LiteralPath (Join-Path $tempRoot 'test_log.txt') | Select-Object -Last 35
if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Error $_ }
    exit 1
}
Write-Host 'AVTR-1-win installer mock tests passed (isolated under tests\.tmp).'
