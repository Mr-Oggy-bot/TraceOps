$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'docker.ps1')
& $DockerCli compose version
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is unavailable' }
& $DockerCli info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0) { throw 'Docker daemon is unavailable' }
