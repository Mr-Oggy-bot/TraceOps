# Compatibility entry point. Uses the same synthetic demo, migrations and stack.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'community.ps1') demo
if ($LASTEXITCODE) { exit $LASTEXITCODE }
