$ErrorActionPreference = 'Stop'
$dockerCommand = Get-Command docker -ErrorAction SilentlyContinue
$dockerPath = if ($dockerCommand) { $dockerCommand.Source } else { $null }
if (-not $dockerPath) {
    foreach ($candidate in @(
        (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin\docker.exe'),
        'C:\Program Files\Docker\Docker\resources\bin\docker.exe'
    )) {
        if (Test-Path -LiteralPath $candidate) { $dockerPath = $candidate; break }
    }
}
if (-not $dockerPath) { throw 'Docker Desktop is not installed. Install it and complete first launch.' }
& $dockerPath info --format '{{.ServerVersion}}' 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Open Docker Desktop and wait for its engine to run, then retry.' }
& $dockerPath compose --project-directory $PSScriptRoot -f (Join-Path $PSScriptRoot 'compose.yaml') up -d --wait --wait-timeout 60 redis
if ($LASTEXITCODE -ne 0) { throw 'The Redis container could not be started.' }
$redisReply = & $dockerPath compose --project-directory $PSScriptRoot -f (Join-Path $PSScriptRoot 'compose.yaml') exec -T redis redis-cli ping
if ($LASTEXITCODE -ne 0 -or $redisReply -notcontains 'PONG') { throw 'Redis did not return PONG.' }
Write-Output 'GFMS Redis is ready at 127.0.0.1:6379.'
