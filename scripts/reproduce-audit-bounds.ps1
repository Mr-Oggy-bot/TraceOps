# Preserved pre-fix image, fresh isolated DB. Expected outcome is reproduction of defects.
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
$repoRoot=Split-Path $PSScriptRoot -Parent
$env:API_PORT='18084'
$arguments=@('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'infrastructure/docker-compose.yml'),'-f',(Join-Path $repoRoot 'docs/audits/remediation-baseline.yml'),'-p','traceops-m1-remediation-reproduce')
function Run([string[]]$Tail){ & $DockerCli @arguments @Tail; if($LASTEXITCODE -ne 0){throw 'Pre-fix reproduction failed'} }
try {
    Run @('up','--no-build','-d','api')
    Run @('run','--rm','--no-deps','test','python','-m','pytest','-q','-s','-p','no:cacheprovider','/audit/test_edges.py::test_expiry_during_processing_rolls_back_then_two_claimers_are_serialized','/audit/test_edges.py::test_defect_session_cap_is_not_atomic_under_concurrent_inserts','/audit/test_http_observation.py')
} finally { & $DockerCli @arguments stop api db }
