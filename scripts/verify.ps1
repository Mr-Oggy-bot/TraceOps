param([ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$Project = ('traceops-m1-remediation-'+[guid]::NewGuid().ToString('N').Substring(0,8)), [int]$Port=18083)
# Always use a fresh isolated project. Never reset or reuse a prior database.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
$composeArgs = @('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'infrastructure/docker-compose.yml'),'-f',(Join-Path $repoRoot 'infrastructure/compose.remediation.yml'),'-p',$Project)
$previousPort = $env:API_PORT
$env:API_PORT = "$Port"
function Compose([string[]]$Arguments) {
    & $DockerCli @composeArgs @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Verification failed: $($Arguments[0])" }
}
try {
    $volumes = & $DockerCli volume ls --format '{{.Name}}'
    if ($volumes -contains "${Project}_postgres") { throw 'Choose a fresh -Project; existing databases are never reset.' }
    Write-Output "Verification project: $Project"
    Compose @('up','--build','-d','api','worker')
    Compose @('run','--rm','test')
    Compose @('stop','worker')
    Compose @('run','--rm','test','python','-m','pytest','-q','-p','no:cacheprovider','tests/recovery_checks.py')
    $verificationKey = [guid]::NewGuid().ToString()
    $testPrefix = @('run','--rm','--no-deps','-e',"VERIFY_KEY=$verificationKey",'test','python','-m','pytest','-q','-p','no:cacheprovider')
    Compose ($testPrefix + @('tests/lifecycle_checks.py::test_accept_before_api_termination'))
    Compose @('kill','api')
    Compose @('start','api')
    Compose @('stop','db')
    Compose ($testPrefix + @('tests/lifecycle_checks.py::test_database_outage_truthful'))
    Compose @('start','db')
    Compose ($testPrefix + @('tests/lifecycle_checks.py::test_acknowledged_input_survives_api_and_database_restart'))
    Compose @('start','worker')
    Compose ($testPrefix + @('tests/lifecycle_checks.py::test_restarted_worker_publishes_once'))
    Compose @('stop','worker')
    Compose @('run','--rm','--no-deps','-e','PYTHONPATH=/srv','test','python','/remediation/reset_rate_window.py')
    Compose @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/audit/test_adversarial.py','-k','concurrent_same_key or concurrent_admission_capacity or two_publishers or job_insert_failure or database_interruption_mid or reader_write_denials or immediate_process_exit')
    Compose @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/remediation/checks.py')
    Compose @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/remediation/extended.py')
    Compose @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/remediation/storage.py')
} finally {
    # Preserve every byte of test data while freeing resources, including on failure.
    & $DockerCli @composeArgs stop api worker db
    $env:API_PORT = $previousPort
}
