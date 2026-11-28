$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$frontendRoot = Join-Path $repoRoot 'frontend'
$frontendPort = 5173
if ($env:NEXORA_FRONTEND_PORT) { $frontendPort = [int]$env:NEXORA_FRONTEND_PORT }

if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot 'node_modules'))) {
    throw 'Frontend dependencies are missing. Run npm install in frontend/ first.'
}

Push-Location $frontendRoot
try {
    # npm.ps1 can be blocked by PowerShell execution policy on Windows.
    # Calling the command shim keeps startup independent of that policy.
    & (Join-Path (Split-Path (Get-Command node.exe -ErrorAction Stop).Source -Parent) 'npm.cmd') run dev -- --host 127.0.0.1 --port $frontendPort --strictPort
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}
