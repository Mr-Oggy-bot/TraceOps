$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $repoRoot '.env'
if (Test-Path -LiteralPath $envPath) { throw '.env already exists; preserving existing credentials' }
$lines = @()
foreach ($name in @('DB_ADMIN_PASSWORD','DB_API_PASSWORD','DB_WORKER_PASSWORD','DB_READER_PASSWORD','BOOTSTRAP_SECRET')) {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $lines += "$name=$([BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant())"
}
[IO.File]::WriteAllLines($envPath, $lines, (New-Object Text.UTF8Encoding($false)))
Write-Output 'Created local .env with random credentials; values are not printed.'
