$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$taskTemp = Join-Path $repoRoot 'data\cache\tmp'
New-Item -ItemType Directory -Path $taskTemp -Force | Out-Null
$env:TEMP = $taskTemp
$env:TMP = $taskTemp
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$python = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup/setup-backend.ps1 to create the backend virtual environment.' }
Push-Location (Join-Path $repoRoot 'backend')
try {
    Write-Host 'Running isolated backend unit tests'
    & $python -m unittest discover -s tests -p 'test_*.py' -v
    $unitTestExitCode = $LASTEXITCODE
} finally { Pop-Location }
if ($unitTestExitCode -ne 0) { exit $unitTestExitCode }

$suite = @(
    'backend/scripts/test_agent_foundation.py',
    'backend/scripts/test_end_to_end_pipeline.py',
    'backend/scripts/test_multisource_discovery.py',
    'backend/scripts/test_individual_extraction_regressions.py',
    'backend/scripts/test_linkedin_metadata_parser.py'
)
foreach ($relative in $suite) {
    $path = Join-Path $repoRoot $relative
    if (-not (Test-Path -LiteralPath $path)) { throw "Expected regression suite file is missing: $relative" }
    Write-Host "Running $relative"
    $previousEncoding = $env:PYTHONIOENCODING
    $env:PYTHONIOENCODING = 'utf-8'
    & $python $path
    $env:PYTHONIOENCODING = $previousEncoding
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
