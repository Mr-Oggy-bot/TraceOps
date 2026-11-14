param([ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$Project='traceops-m1-audit-20261114',[int]$Port=18080)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) -Parent
. (Join-Path $repoRoot 'scripts/docker.ps1')
$script:AuditArgs = @('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'infrastructure/docker-compose.yml'),'-f',(Join-Path $PSScriptRoot 'compose.audit.yml'),'-p',$Project)
$env:API_PORT = "$Port"
$existing = & $DockerCli volume ls --format '{{.Name}}'
if ($existing -contains "${Project}_postgres") { throw 'Baseline requires a fresh audit project; select a new -Project, never reset an existing volume.' }
function AuditCompose([string[]]$Arguments) {
    & $DockerCli @script:AuditArgs @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Audit command failed: $($Arguments[0])" }
}
AuditCompose @('up','--build','-d','api','worker')
AuditCompose @('run','--rm','test')
AuditCompose @('stop','worker')
AuditCompose @('run','--rm','test','python','-m','pytest','-q','-p','no:cacheprovider','tests/recovery_checks.py')
$verificationKey = [guid]::NewGuid().ToString()
$prefix = @('run','--rm','--no-deps','-e',"VERIFY_KEY=$verificationKey",'test','python','-m','pytest','-q','-p','no:cacheprovider')
AuditCompose ($prefix + @('tests/lifecycle_checks.py::test_accept_before_api_termination'))
AuditCompose @('kill','api')
AuditCompose @('start','api')
AuditCompose @('stop','db')
AuditCompose ($prefix + @('tests/lifecycle_checks.py::test_database_outage_truthful'))
AuditCompose @('start','db')
AuditCompose ($prefix + @('tests/lifecycle_checks.py::test_acknowledged_input_survives_api_and_database_restart'))
AuditCompose @('start','worker')
AuditCompose ($prefix + @('tests/lifecycle_checks.py::test_restarted_worker_publishes_once'))
