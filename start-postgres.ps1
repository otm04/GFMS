$ErrorActionPreference = 'Stop'
$localData = [Environment]::GetFolderPath('LocalApplicationData')
if (-not $localData) { $localData = $env:LOCALAPPDATA }
$pgRoot = Join-Path $localData 'GFMS'
$pgControl = Join-Path $pgRoot 'PostgreSQL17\pgsql\bin\pg_ctl.exe'
$pgData = Join-Path $pgRoot 'postgres-data'
if (-not (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    throw "Cannot access the existing PostgreSQL data folder at '$pgData'. Run under the Windows account used for setup. Do not reinitialize or delete the database."
}
if (-not (Test-Path -LiteralPath $pgControl)) {
    throw "PostgreSQL executable is missing at '$pgControl'. The database data has not been changed."
}
& $pgControl -D $pgData status *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Output 'GFMS PostgreSQL is already running.'
    return
}
$pgLog = Join-Path $pgRoot 'postgres.log'
$pgProcess = Start-Process -FilePath $pgControl -ArgumentList @('-D', "`"$pgData`"", '-l', "`"$pgLog`"", '-w', 'start') -WindowStyle Hidden -PassThru
# Wait only for pg_ctl, not the long-lived PostgreSQL process it starts.
# Start-Process -Wait waits for the descendant process tree on Windows.
if (-not $pgProcess.WaitForExit(60000)) {
    throw "PostgreSQL startup did not finish within 60 seconds. Check $pgLog"
}
$pgProcess.Refresh()
if ($pgProcess.ExitCode -ne 0) { throw "PostgreSQL startup failed. Check $pgLog" }
Write-Output 'GFMS PostgreSQL is running on localhost.'
