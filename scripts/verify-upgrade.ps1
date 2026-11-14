# Upgrade ONLY the regression-created pre-fix project. No original audit/dev data.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
$repoRoot=Split-Path $PSScriptRoot -Parent
$env:API_PORT='18081'
$base=@('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'infrastructure/docker-compose.yml'))
$oldArgs=$base+@('-f',(Join-Path $repoRoot 'docs/audits/remediation-baseline.yml'),'-p','traceops-m1-remediation-before')
$newArgs=$base+@('-f',(Join-Path $repoRoot 'infrastructure/compose.remediation.yml'),'-p','traceops-m1-remediation-before')
function Old([string[]]$Arguments) { & $DockerCli @oldArgs @Arguments; if($LASTEXITCODE -ne 0){throw 'Old-fixture verification failed'} }
function New([string[]]$Arguments) { & $DockerCli @newArgs @Arguments; if($LASTEXITCODE -ne 0){throw 'Upgrade verification failed'} }
# Reproduce A01 once more with the preserved pre-fix image, in this test project.
Old @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/audit/test_adversarial.py::test_defect_storage_cap_counts_compressed_values')
Old @('stop','api')
$before=(Old @('run','--rm','--no-deps','-e','PYTHONPATH=/srv','test','python','/remediation/upgrade_snapshot.py')) | Select-Object -Last 1
New @('up','--build','-d','api')
$after=(New @('run','--rm','--no-deps','-e','PYTHONPATH=/srv','test','python','/remediation/upgrade_snapshot.py')) | Select-Object -Last 1
$first=$before|ConvertFrom-Json; $second=$after|ConvertFrom-Json
foreach($property in $first.PSObject.Properties) {
    if($second.($property.Name) -ne $property.Value){throw "Historical data changed: $($property.Name)"}
}
if($second.charged_total -ne $first.canonical_total){throw 'Backfill byte count mismatch'}
$evidence=Join-Path $repoRoot 'docs/audits/remediation_evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
[IO.File]::WriteAllText((Join-Path $evidence 'upgrade_before.json'),$before)
[IO.File]::WriteAllText((Join-Path $evidence 'upgrade_after.json'),$after)
New @('run','--rm','--no-deps','test','python','-m','pytest','-q','-p','no:cacheprovider','/remediation/upgrade_checks.py')
Write-Output 'Upgrade preserved historical fingerprints and backfilled exact logical bytes.'
