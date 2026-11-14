$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
$repoRoot = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $repoRoot '.env'
$settings = @{}
foreach ($line in Get-Content -LiteralPath $envPath) {
    if ($line -match '^([A-Z_]+)=(.*)$') { $settings[$matches[1]] = $matches[2] }
}
$port = if ($settings['API_PORT']) { $settings['API_PORT'] } else { '8000' }
$base = "http://127.0.0.1:$port/api/v1"
$session = Invoke-RestMethod -Method Post -Uri "$base/session" -Headers @{'X-Bootstrap-Secret'=$settings['BOOTSTRAP_SECRET']}
$headers = @{Authorization="Bearer $($session.access_token)"}
try {
    $seedOutput = & $DockerCli compose --env-file $envPath -f (Join-Path $repoRoot 'infrastructure/docker-compose.yml') exec -T api python -m app.seed
    if ($LASTEXITCODE -ne 0) { throw 'Database seed failed' }
    $jobId = ($seedOutput | ConvertFrom-Json).job_id
    for ($attempt=0; $attempt -lt 60; $attempt++) {
        $job = Invoke-RestMethod -Uri "$base/jobs/$jobId" -Headers $headers
        if ($job.state -in @('SUCCEEDED','PARTIAL','FAILED','EXPIRED')) { break }
        Start-Sleep -Milliseconds 500
    }
    if ($job.state -ne 'SUCCEEDED') { throw "Seed did not succeed: $($job.state)" }
    $incidents = Invoke-RestMethod -Uri "$base/incidents?dataset_id=$($job.dataset_id)" -Headers $headers
    [pscustomobject]@{JobId=$jobId; State=$job.state; Dataset=$job.dataset_id; Logs=$job.summary.accepted; Incidents=$incidents.items.Count}
} finally {
    Invoke-RestMethod -Method Delete -Uri "$base/session" -Headers $headers | Out-Null
}
