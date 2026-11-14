param(
    [int]$Seed = 17,
    [ValidateSet('tuning', 'heldout')][string]$Split = 'tuning',
    [ValidateRange(1, 10)][int]$CasesPerFamily = 1
)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
$previousPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = Join-Path $repoRoot 'backend'
    $runtimePath = Join-Path $repoRoot "data/generated/$Split-$Seed"
    $labelsPath = Join-Path $repoRoot "data/labels/$Split-$Seed"
    python -m app.fixtures --seed $Seed --split $Split --cases-per-family $CasesPerFamily --runtime-dir $runtimePath --labels-dir $labelsPath
    if ($LASTEXITCODE -ne 0) { throw 'Fixture generation failed; existing output is never overwritten' }
} finally { $env:PYTHONPATH = $previousPath }
