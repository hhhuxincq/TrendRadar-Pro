param(
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSCommandPath
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$checkPath = Join-Path $projectRoot 'check-deployment.py'

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'TrendRadar virtual environment is missing.'
}

Set-Location -LiteralPath $projectRoot
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'

if ($Check) {
    & $pythonPath $checkPath
    exit $LASTEXITCODE
}

$logDirectory = Join-Path $projectRoot 'logs'
[void][IO.Directory]::CreateDirectory($logDirectory)
$logPath = Join-Path $logDirectory ("trendradar-" + (Get-Date -Format 'yyyyMMdd') + '.log')
$startedAt = Get-Date -Format o
Add-Content -LiteralPath $logPath -Value ([Environment]::NewLine + "===== run started $startedAt =====") -Encoding utf8
& $pythonPath -m trendradar *>> $logPath
$exitCode = $LASTEXITCODE
Add-Content -LiteralPath $logPath -Value "===== run finished $(Get-Date -Format o), exit $exitCode =====" -Encoding utf8
exit $exitCode
