<#
.SYNOPSIS
    Khoi chay tron bo he thong tich hop TH10 (Mosquitto TLS/ACL + Ingest da node + Hub HTTPS/RBAC + Dashboard web).
.EXAMPLE
    .\TH10\scripts\start_system.ps1 -BrokerHost greenhouse.local
.EXAMPLE
    .\TH10\scripts\start_system.ps1 -BrokerHost 127.0.0.1 -InsecureHttp
#>
param(
    [string]$BrokerHost = "127.0.0.1",
    [int]$MqttPort = 8883,
    [int]$HubPort = 8443,
    [string]$Bind = "127.0.0.1",
    [switch]$SkipBroker,
    [switch]$InsecureHttp
)

$ErrorActionPreference = "Stop"
$Th10Dir = Split-Path -Parent $PSScriptRoot
$RepoDir = Split-Path -Parent $Th10Dir
$PythonExe = @(
    (Join-Path $Th10Dir ".venv\Scripts\python.exe"),
    (Join-Path $RepoDir "TH5\.venv\Scripts\python.exe")
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $PythonExe) { $PythonExe = "python" }
$PrivateDir = Join-Path $Th10Dir "broker\private"
$CaFile = Join-Path $PrivateDir "ca.crt"
$CertFile = Join-Path $PrivateDir "server.crt"
$KeyFile = Join-Path $PrivateDir "server.key"
$DbFile = Join-Path $Th10Dir "data\greenhouse.db"
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$IngestLog = Join-Path $Th10Dir "logs\ingest_$Stamp.jsonl"
$AuditLog = Join-Path $Th10Dir "logs\access_$Stamp.jsonl"
$DecisionLog = Join-Path $Th10Dir "logs\decisions_$Stamp.jsonl"

if (-not (Test-Path $CaFile)) {
    Write-Host "Chua thay chung chi TLS tai $PrivateDir." -ForegroundColor Yellow
    Write-Host "Hay chay truoc: python TH10/broker/provision.py $BrokerHost" -ForegroundColor Cyan
    exit 1
}

function Read-RequiredSecret([string]$EnvName, [string]$Prompt, [int]$MinLen = 1) {
    $current = [Environment]::GetEnvironmentVariable($EnvName, "Process")
    if ($current -and $current.Length -ge $MinLen) { return $current }
    $secure = Read-Host $Prompt -AsSecureString  # Tuong thich ca Windows PowerShell 5.1 lan PowerShell 7
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $val = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if (-not $val -or $val.Length -lt $MinLen) {
        throw "Bien $EnvName phai co it nhat $MinLen ky tu."
    }
    [Environment]::SetEnvironmentVariable($EnvName, $val, "Process")
    return $val
}

Read-RequiredSecret "TH10_INGEST_PASSWORD" "Mat khau MQTT ingest-service" 1 | Out-Null
Read-RequiredSecret "TH10_CONTROL_PASSWORD" "Mat khau MQTT control-service" 1 | Out-Null
$opToken = Read-RequiredSecret "TH10_OPERATOR_TOKEN" "Bearer token Operator (toi thieu 24 ky tu)" 24
$adToken = Read-RequiredSecret "TH10_ADMIN_TOKEN" "Bearer token Admin khac Operator (toi thieu 24 ky tu)" 24
if ($opToken -eq $adToken) {
    throw "Token Operator va Admin khong duoc trung nhau."
}

if (-not $SkipBroker) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    docker info *> $null
    $dockerOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevEap
    if (-not $dockerOk) {
        throw "Docker Engine chua chay! Vui long mo Docker Desktop truoc khi khoi dong he thong."
    }
    Write-Host "[1/3] Khoi dong Mosquitto TLS + ACL (cong $MqttPort)..." -ForegroundColor Green
    docker compose -f (Join-Path $Th10Dir "docker-compose.yml") up -d
}

Write-Host "[2/3] Khoi dong bo thu SQLite WAL da node (TH5/ingest_service.py)..." -ForegroundColor Green
$ingestProc = Start-Process -FilePath $PythonExe -ArgumentList @(
    (Join-Path $RepoDir "TH5\ingest_service.py"),
    "--host", $BrokerHost,
    "--port", "$MqttPort",
    "--mqtt-ca", $CaFile,
    "--username", "ingest-service",
    "--topic", "sv23110186/+/telemetry",
    "--device", "any",
    "--db", $DbFile,
    "--log", $IngestLog
) -PassThru -NoNewWindow

Start-Sleep -Seconds 1

Write-Host "[3/3] Khoi dong May chu tich hop TH10 + Dashboard web..." -ForegroundColor Green
$hubArgs = @(
    (Join-Path $Th10Dir "services\hub_server.py"),
    "--bind", $Bind,
    "--port", "$HubPort",
    "--mqtt-host", $BrokerHost,
    "--mqtt-port", "$MqttPort",
    "--mqtt-ca", $CaFile,
    "--db", $DbFile,
    "--audit", $AuditLog,
    "--decision-log", $DecisionLog
)
if ($InsecureHttp) {
    $hubArgs += "--insecure-http"
} else {
    $hubArgs += @("--cert", $CertFile, "--key", $KeyFile)
}

try {
    & $PythonExe @hubArgs
} finally {
    if ($ingestProc -and -not $ingestProc.HasExited) {
        Write-Host "Dang dung bo thu SQLite da node..." -ForegroundColor Yellow
        Stop-Process -Id $ingestProc.Id -ErrorAction SilentlyContinue
    }
}
