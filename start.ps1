# Bootstrap a checkout-local virtual environment and launch the prebuilt workbench.
$ErrorActionPreference = "Stop"
$bootstrap = Join-Path $PSScriptRoot "scripts/start_local.py"
$venvPython = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
if (Test-Path -LiteralPath $venvPython) {
    & $venvPython $bootstrap @args
} elseif ($env:BASE_PYTHON) {
    & $env:BASE_PYTHON $bootstrap @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $bootstrap @args
} else {
    & python $bootstrap @args
}
exit $LASTEXITCODE
