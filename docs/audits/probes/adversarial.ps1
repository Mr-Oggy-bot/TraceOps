param([ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$Project='traceops-m1-audit-20261114',[int]$Port=18080)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) -Parent
. (Join-Path $repoRoot 'scripts/docker.ps1')
$auditArgs = @('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'infrastructure/docker-compose.yml'),'-f',(Join-Path $PSScriptRoot 'compose.audit.yml'),'-p',$Project)
$env:API_PORT = "$Port"
& $DockerCli @auditArgs stop worker
if ($LASTEXITCODE -ne 0) { throw 'Cannot stop audit worker' }
& $DockerCli @auditArgs run --rm --no-deps test python -m pytest -s -q -p no:cacheprovider /audit/test_adversarial.py
if ($LASTEXITCODE -ne 0) { throw 'Probe execution failed; inspect assertions, no application fixes authorized' }
