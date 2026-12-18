$ErrorActionPreference = 'Stop'

function Show-Usage {
    Write-Host @'
Usage: scripts\install_avtr1_win.ps1 [options]

Prepares the native Windows AVTR-1 runtime for Nora:
  - updates the public avtr-1-win repository and its Git LFS bundle
  - ensures the AVTR-1 helper packages exist in the shared Nora venv
  - installs the AVTR-1 Windows package in editable mode
  - validates the AMPERE_PLUS engine bundle and loads the native pipeline

Options:
  --dry-run, -n     show the steps and change nothing
  --help, -h        show this help

Prerequisites: Windows x64, NVIDIA GPU, Git with Git LFS, Python 3.12,
the shared venv from install_env.cmd, and network access for the first clone.
The existing WSL profile/installer (avtr1) is not touched.
'@
}

$dryRun = $false
foreach ($arg in $args) {
    if ($arg -eq '--help' -or $arg -eq '-h') {
        Show-Usage
        exit 0
    }
    if ($arg -eq '--dry-run' -or $arg -eq '-n') {
        $dryRun = $true
        continue
    }
    Write-Host "[AVTR-1-win] Unknown option: $arg"
    Show-Usage
    exit 2
}

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$target = Join-Path $root 'server\avtr-1-win'
$sharedPython = Join-Path $root 'venv\Scripts\python.exe'
$repoUrl = 'https://github.com/rainman74/avtr-1-win.git'
$engineRoot = Join-Path $target 'artifacts-ampere-plus\main'
$engines = @(
    (Join-Path $engineRoot 'renderer_runtime_artifacts_cc\decoder_b5_fp32.engine'),
    (Join-Path $engineRoot 'renderer_runtime_artifacts_cc\warp_network_b5_fp16.engine'),
    (Join-Path $engineRoot 'renderer_runtime_artifacts_cc\modnet_b5_fp16.engine'),
    (Join-Path $engineRoot 'renderer_runtime_artifacts_cc\stitch_network_b5_fp16.engine'),
    (Join-Path $engineRoot 'speech2motion_runtime_artifacts_cc\avtr1_encode_fp16.engine'),
    (Join-Path $engineRoot 'speech2motion_runtime_artifacts_cc\avtr1_decode_fp16.engine'),
    (Join-Path $engineRoot 'speech2motion_runtime_artifacts_cc\hubert_lbs_fp16.engine')
)
$sharedFiles = @(
    (Join-Path $target 'artifacts\main\avtr1_normalizer.safetensors'),
    (Join-Path $target 'artifacts\main\renderer_runtime_artifacts\libgrid_sample_3d_plugin.dll')
)

Write-Host "[AVTR-1-win] Nora root: $root"
Write-Host "[AVTR-1-win] Repo:      $target"
Write-Host '[AVTR-1-win] Engine bundle: AMPERE_PLUS (artifacts-ampere-plus\main)'
if ($dryRun) { Write-Host '[AVTR-1-win] DRY RUN - no files, packages, or repositories will change.' }

$git = Get-Command git.exe -ErrorAction SilentlyContinue
if (-not $git) {
    Write-Host '[AVTR-1-win] git.exe is missing.'
    exit 2
}
& git.exe lfs version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host '[AVTR-1-win] git-lfs is missing. Install Git LFS and run git lfs install.'
    exit 2
}
if (-not (Test-Path -LiteralPath $sharedPython)) {
    Write-Host "[AVTR-1-win] Shared Nora venv missing: $sharedPython"
    Write-Host '[AVTR-1-win] Run scripts\install_env.cmd first.'
    exit 2
}

function Find-Uv {
    $candidates = @()
    if ($env:NORA_UV) { $candidates += $env:NORA_UV }
    $cmd = Get-Command uv.exe -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\uv.exe') }
    $candidates += (Join-Path (Split-Path -Parent $root) 'Python\Scripts\uv.exe')
    foreach ($candidate in ($candidates | Where-Object { $_ } | Select-Object -Unique)) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return $null
}
$uv = Find-Uv
if (-not $uv) {
    Write-Host '[AVTR-1-win] uv.exe is missing; run scripts\install_env.cmd first.'
    exit 2
}
$gpu = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue
if ($gpu) {
    & nvidia-smi.exe --query-gpu=name,memory.total --format=csv,noheader | ForEach-Object { Write-Host "[AVTR-1-win] GPU: $_" }
} else {
    Write-Host '[AVTR-1-win] WARNING: nvidia-smi.exe was not found.'
}

# Additive helper dependencies for the AVTR-1 renderer/build helpers.  Never
# upgrade or replace the existing Nora/Torch/TensorRT stack here.
$helperCheck = @'
import importlib.util
mods = ['roma', 'attrs', 'tenacity', 'onnx_graphsurgeon']
missing = [m for m in mods if importlib.util.find_spec(m) is None]
print(','.join(missing))
'@
$missingModules = (& $sharedPython -c $helperCheck) -join ''
if ($LASTEXITCODE -ne 0) {
    Write-Host '[AVTR-1-win] Could not inspect the shared venv.'
    exit 1
}
$missingModules = $missingModules.Trim()
if ($missingModules) {
    $helperSpecs = @('roma==1.8.1', 'attrs==26.1.0', 'tenacity==9.2.1', 'onnx-graphsurgeon==0.6.1')
    if ($dryRun) {
        Write-Host "[dry-run] install missing helper packages into shared venv: $($helperSpecs -join ' ')"
    } else {
        Write-Host "[AVTR-1-win] Installing missing helper packages: $missingModules"
        $uvArgs = @('pip', 'install', '--python', $sharedPython, '--no-deps') + $helperSpecs
        & $uv @uvArgs
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[AVTR-1-win] Installing helper packages failed.'
            exit 1
        }
    }
} else {
    Write-Host '[AVTR-1-win] Helper packages already present in shared venv.'
}

# Clone or fast-forward the public standalone repo.  Refuse to overwrite local
# modifications; the installer is intentionally non-destructive.
if (Test-Path -LiteralPath $target) {
    if (-not (Test-Path -LiteralPath (Join-Path $target '.git'))) {
        Write-Host "[AVTR-1-win] Target exists but is not a git checkout: $target"
        exit 1
    }
    $dirty = (& git.exe -C $target status --porcelain) -join "`n"
    if ($dirty.Trim() -and -not $dryRun) {
        Write-Host "[AVTR-1-win] Target checkout has local changes; refusing to update: $target"
        exit 1
    }
    if ($dryRun) {
        Write-Host "[dry-run] git -C `"$target`" fetch origin main; merge --ff-only origin/main; git lfs pull"
    } else {
        & git.exe -C $target lfs install --local
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & git.exe -C $target fetch origin main
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & git.exe -C $target merge --ff-only origin/main
        if ($LASTEXITCODE -ne 0) {
            Write-Host '[AVTR-1-win] Could not fast-forward the checkout. Resolve local/remote history first.'
            exit 1
        }
        & git.exe -C $target lfs pull
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} else {
    if ($dryRun) {
        Write-Host "[dry-run] git clone $repoUrl `"$target`"; git -C `"$target`" lfs pull"
    } else {
        & git.exe clone $repoUrl $target
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & git.exe -C $target lfs install --local
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & git.exe -C $target lfs pull
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}

if ($dryRun) {
    Write-Host "[dry-run] verify $($engines.Count) AMPERE_PLUS engine files and the shared model/plugin files"
    Write-Host "[dry-run] install AVTR-1 Windows package editable into the shared venv"
    Write-Host '[dry-run] load Pipeline.from_artifacts with AVTR1_ENGINE_BUNDLE=ampere-plus'
    Write-Host '[AVTR-1-win] DRY RUN complete - nothing was installed or changed.'
    exit 0
}

$missingFiles = @()
foreach ($path in @($engines) + @($sharedFiles)) {
    if (-not (Test-Path -LiteralPath $path) -or (Get-Item -LiteralPath $path).Length -le 0) {
        $missingFiles += $path
    }
}
if ($missingFiles.Count -gt 0) {
    Write-Host '[AVTR-1-win] Missing or empty runtime files:'
    $missingFiles | ForEach-Object { Write-Host "  $_" }
    Write-Host '[AVTR-1-win] Run git lfs pull in the target checkout.'
    exit 1
}

Write-Host '[AVTR-1-win] Installing native AVTR-1 package into the shared venv (no dependency upgrades)...'
& $uv pip install --python $sharedPython --no-deps --no-build-isolation -e $target
if ($LASTEXITCODE -ne 0) {
    Write-Host '[AVTR-1-win] Editable package installation failed.'
    exit 1
}

# Use the AMPERE_PLUS bundle explicitly for the native Nora integration.
$env:AVTR1_ENGINE_BUNDLE = 'ampere-plus'
Remove-Item Env:AVTR1_ENGINE_DIR -ErrorAction SilentlyContinue
Remove-Item Env:AVTR1_LOCAL_STORAGE -ErrorAction SilentlyContinue
$pushed = $false
try {
    Push-Location -LiteralPath $target
    $pushed = $true
    & $sharedPython -c "from avtr1_renderer.pipeline import Pipeline; p, r = Pipeline.from_artifacts(avatar_ids=[], out_size=(720, 1280)); print('AVTR1_WINDOWS_PIPELINE_LOAD_OK')"
    if ($LASTEXITCODE -ne 0) {
        Write-Host '[AVTR-1-win] Pipeline load failed.'
        exit 1
    }
} finally {
    if ($pushed) { Pop-Location }
}

Write-Host '[AVTR-1-win] Installation complete. Engine bundle: AMPERE_PLUS.'
Write-Host '[AVTR-1-win] Existing avtr1 WSL installation was not changed.'
