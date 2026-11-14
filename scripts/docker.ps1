# Dot-source to resolve stale PATH after a per-user Docker Desktop installation.
$dockerCommand = Get-Command docker -ErrorAction SilentlyContinue
if ($dockerCommand) { $script:DockerCli = $dockerCommand.Source }
else {
    $script:DockerCli = Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe'
    if (-not (Test-Path -LiteralPath $script:DockerCli)) { throw 'Docker CLI unavailable' }
}
