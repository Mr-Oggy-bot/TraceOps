$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
& $DockerCli compose --env-file (Join-Path $repoRoot '.env') -f (Join-Path $repoRoot 'infrastructure/docker-compose.yml') up --build -d api worker
if ($LASTEXITCODE -ne 0) { throw 'M1 startup failed' }
$apiPort = '8000'
foreach ($line in Get-Content -LiteralPath (Join-Path $repoRoot '.env')) {
    if ($line -match '^API_PORT=(\d+)$') { $apiPort = $matches[1] }
}
for ($attempt=0; $attempt -lt 60; $attempt++) {
    try {
        $ready = Invoke-RestMethod -Uri "http://127.0.0.1:$apiPort/api/v1/ready" -TimeoutSec 3
        if ($ready.status -eq 'ready') { Write-Output "M1 ready at http://127.0.0.1:$apiPort"; return }
    } catch { Start-Sleep -Milliseconds 500 }
}
throw 'M1 did not become ready within the bounded startup wait'
