param([ValidateSet('demo','status','stop','test','evaluate')][string]$Action='demo')
$ErrorActionPreference='Stop'
python (Join-Path $PSScriptRoot 'community.py') $Action
if ($LASTEXITCODE) { exit $LASTEXITCODE }
