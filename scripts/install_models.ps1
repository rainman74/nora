param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ModelArgs
)

$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'venv\Scripts\python.exe'
$tool = Join-Path $PSScriptRoot 'install_models.py'

if (-not (Test-Path -LiteralPath $py)) {
    Write-Host '[Nora] venv missing - run install_env.ps1 first ...'
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'install_env.ps1')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
if (-not (Test-Path -LiteralPath $py)) {
    Write-Host '[Nora] ERROR: venv\Scripts\python.exe is missing.' -ForegroundColor Red
    exit 1
}

& $py $tool @ModelArgs
exit $LASTEXITCODE
