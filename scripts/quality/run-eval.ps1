$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup/setup-backend.ps1 to create the backend virtual environment.' }
& $python (Join-Path $repoRoot 'backend\scripts\run_eval.py') @args
exit $LASTEXITCODE
