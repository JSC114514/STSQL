$ErrorActionPreference = "Stop"
$venv = Join-Path $PSScriptRoot ".venv"
$python = Join-Path $venv "Scripts/python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    if ($env:BASE_PYTHON) {
        & $env:BASE_PYTHON -m venv $venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv $venv
    } else {
        & python -m venv $venv
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $python -m pip install --disable-pip-version-check --quiet -r (Join-Path $PSScriptRoot "requirements-demo.txt")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python (Join-Path $PSScriptRoot "run_demo.py") @args
exit $LASTEXITCODE
