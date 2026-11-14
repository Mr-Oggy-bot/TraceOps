$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
$previousPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = Join-Path $repoRoot 'backend'
    python -m unittest discover -s (Join-Path $repoRoot 'backend/tests') -p test_foundation.py -v
    if ($LASTEXITCODE -ne 0) { throw 'Foundation tests failed' }
} finally { $env:PYTHONPATH = $previousPath }
