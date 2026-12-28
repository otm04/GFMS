$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$logDirectory = Join-Path $projectRoot '.tmp'

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Python environment missing. Follow the installation steps in README.md first.'
}

try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2
    if ($health.status -eq 'ok' -and $health.market_provider) {
        Write-Output 'GFMS is already running: http://127.0.0.1:8000/'
        return
    }
} catch {
    # An unavailable server is expected before startup.
}

# The health endpoint also verifies database connectivity. Only start dependencies
# if the application is not already healthy.
$projectEnv = Join-Path $projectRoot '.env'
if ((Test-Path -LiteralPath $projectEnv) -and
    (Select-String -LiteralPath $projectEnv -Pattern '^DATABASE_URL=.*postgresql.*127\.0\.0\.1:5432/gfms' -Quiet)) {
    & (Join-Path $projectRoot 'start-postgres.ps1')
}

New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
if ((Test-Path -LiteralPath $projectEnv) -and
    (Select-String -LiteralPath $projectEnv -Pattern '^REDIS_URL=.?(redis://)?(127\.0\.0\.1|localhost):6379' -Quiet)) {
    try { & (Join-Path $projectRoot 'start-redis.ps1') }
    catch { Write-Warning 'Redis is not ready. GFMS will use its memory cache until Docker is running.' }
}
$serverProcess = Start-Process -FilePath $pythonPath `
    -ArgumentList '-m', 'uvicorn', 'gfms.main:create_app', '--factory', '--host', '127.0.0.1', '--port', '8000' `
    -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $logDirectory 'server.stdout.log') `
    -RedirectStandardError (Join-Path $logDirectory 'server.stderr.log')

for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    $serverProcess.Refresh()
    if ($serverProcess.HasExited) {
        throw "Server exited. Read .tmp/server.stderr.log for details."
    }
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2
        if ($health.status -eq 'ok') {
            Write-Output "GFMS running (PID $($serverProcess.Id)): http://127.0.0.1:8000/"
            return
        }
    } catch {
        # Wait for application startup.
    }
}
throw 'Server did not become ready. Read .tmp/server.stderr.log for details.'
