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
    [switch]$InsecureHttp,
    [switch]$GreenhouseWeb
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
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss_fff"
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

$fieldKeys = @("TH10_INGEST_PASSWORD", "TH10_CONTROL_PASSWORD", "TH10_OPERATOR_TOKEN", "TH10_ADMIN_TOKEN")
if ($GreenhouseWeb) {
    $fieldUrl = "http://127.0.0.1:$HubPort/"
    if (-not $InsecureHttp -or $Bind -ne "127.0.0.1") { throw "Mo web nha kinh bang Mo-web-nha-kinh.cmd." }
    $running = $null
    try { $running = Invoke-WebRequest -Uri "${fieldUrl}login.html" -UseBasicParsing -TimeoutSec 2 } catch {}
    if ($running) {
        if ($running.Headers["X-TH10-Profile"] -ne "greenhouse-mqtt") { throw "Cong $HubPort dang phuc vu ung dung khac." }
        $tunnelScript = Join-Path $PSScriptRoot "phone_tunnel.ps1"
        try {
            $publicUrl = (& $tunnelScript -UrlOnly | Select-Object -Last 1)
            if ($publicUrl -and $publicUrl.Trim() -match '^https://') {
                $publicUrl = $publicUrl.Trim()
                Write-Host "Link web co dinh (PC & dien thoai): $publicUrl/" -ForegroundColor Cyan
                Start-Process "$publicUrl/"
                return
            }
        } catch {
            Write-Host "Khong bat duoc link co dinh: $($_.Exception.Message)" -ForegroundColor Yellow
        }
        Write-Host "Dang mo link local du phong: $fieldUrl" -ForegroundColor Yellow
        Start-Process $fieldUrl
        return
    }
    $wifiAddresses = @(
        foreach ($adapter in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
            if ($adapter.NetworkInterfaceType -eq "Wireless80211" -and $adapter.OperationalStatus -eq "Up") {
                $adapter.GetIPProperties().UnicastAddresses | Where-Object {
                    $_.Address.AddressFamily -eq "InterNetwork" -and $_.Address.IPAddressToString -notlike "169.254.*"
                } | ForEach-Object { $_.Address.IPAddressToString }
            }
        }
    )
    if ($wifiAddresses.Count -ne 1) { throw "Hay ket noi laptop vao Wi-Fi VJU Office voi mot dia chi IPv4 hoat dong, roi mo lai." }
    $wifiAddress = $wifiAddresses[0]
    Write-Host "Nguon: MQTT nha kinh. IP Wi-Fi cua laptop: $wifiAddress. Web: $fieldUrl"
    $fieldConfig = Join-Path $Th10Dir "data\field-services.clixml"
    if (Test-Path -LiteralPath $fieldConfig) {
        $saved = Import-Clixml -LiteralPath $fieldConfig
        foreach ($name in $fieldKeys) {
            if ($saved[$name] -and -not [Environment]::GetEnvironmentVariable($name, "Process")) {
                $value = [Net.NetworkCredential]::new("", $saved[$name]).Password
                [Environment]::SetEnvironmentVariable($name, $value, "Process")
            }
        }
    }
}

Read-RequiredSecret "TH10_INGEST_PASSWORD" "Mat khau MQTT ingest-service" 1 | Out-Null
Read-RequiredSecret "TH10_CONTROL_PASSWORD" "Mat khau MQTT control-service" 1 | Out-Null
$opToken = Read-RequiredSecret "TH10_OPERATOR_TOKEN" "Bearer token Operator (toi thieu 24 ky tu)" 24
$adToken = Read-RequiredSecret "TH10_ADMIN_TOKEN" "Bearer token Admin khac Operator (toi thieu 24 ky tu)" 24
if ($opToken -eq $adToken) {
    throw "Token Operator va Admin khong duoc trung nhau."
}

$accountsDb = Join-Path $Th10Dir "data\accounts.db"
$accountsReady = & $PythonExe -c 'import sys; sys.path.insert(0, sys.argv[1]); from services.web_accounts import accounts_initialized; print(int(accounts_initialized(sys.argv[2])))' $Th10Dir $accountsDb
if ($LASTEXITCODE -ne 0) { throw "Khong the kiem tra co so du lieu tai khoan web." }
if ($accountsReady -eq "0") {
    $opPassword = Read-RequiredSecret "TH10_OPERATOR_PASSWORD" "Mat khau web Operator (toi thieu 10 ky tu)" 10
    $adPassword = Read-RequiredSecret "TH10_ADMIN_PASSWORD" "Mat khau web Admin (toi thieu 10 ky tu, khac Operator)" 10
    if ($opPassword -eq $adPassword) {
        throw "Mat khau web Operator va Admin khong duoc trung nhau."
    }
}

if (-not $SkipBroker) {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    docker info *> $null
    $dockerOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $prevEap
    if (-not $dockerOk -and $GreenhouseWeb) {
        Write-Host "Dang khoi dong Docker Desktop..."
        docker desktop start --timeout 90
        $dockerOk = ($LASTEXITCODE -eq 0)
    }
    if (-not $dockerOk) {
        throw "Docker Engine chua chay! Vui long mo Docker Desktop truoc khi khoi dong he thong."
    }
    Write-Host "[1/3] Khoi dong Mosquitto TLS + ACL (cong $MqttPort)..." -ForegroundColor Green
    docker compose -f (Join-Path $Th10Dir "docker-compose.yml") up -d
    if ($LASTEXITCODE -ne 0) { throw "Mosquitto TH10 chua khoi dong. Kiem tra Docker va cong 8883." }
}

Write-Host "[2/3] Khoi dong bo thu SQLite WAL da node (TH5/ingest_service.py)..." -ForegroundColor Green
$ingestProc = Start-Process -FilePath $PythonExe -ArgumentList @(
    ('"' + (Join-Path $RepoDir "TH5\ingest_service.py") + '"'),
    "--host", $BrokerHost,
    "--port", "$MqttPort",
    "--mqtt-ca", ('"' + $CaFile + '"'),
    "--username", "ingest-service",
    "--topic", "sv23110186/+/telemetry",
    "--device", "any",
    "--db", ('"' + $DbFile + '"'),
    "--log", ('"' + $IngestLog + '"')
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

$hubProc = $null
$tunnelStartedByMe = $false
$tunnelScript = Join-Path $PSScriptRoot "phone_tunnel.ps1"
try {
    if ($GreenhouseWeb) {
        $deadline = (Get-Date).AddSeconds(40)
        do {
            if ($ingestProc.HasExited) { throw "Bo thu MQTT da dung. Xem $IngestLog" }
            $subscribed = (Test-Path -LiteralPath $IngestLog) -and
                (Select-String -LiteralPath $IngestLog -Pattern '"event"\s*:\s*"subscribed"' -Quiet)
            if (-not $subscribed) { Start-Sleep -Milliseconds 300 }
        } until ($subscribed -or (Get-Date) -gt $deadline)
        if (-not $subscribed) { throw "Bo thu chua dang ky duoc topic MQTT. Xem $IngestLog" }
        if (-not (Test-Path -LiteralPath $fieldConfig)) {
            $saved = @{}
            foreach ($name in $fieldKeys) {
                $saved[$name] = ConvertTo-SecureString ([Environment]::GetEnvironmentVariable($name)) -AsPlainText -Force
            }
            $saved | Export-Clixml -LiteralPath $fieldConfig
        }
        Write-Host "Da dang ky MQTT. Dang cho ban tin tu ESP32 node01 tren VJU Office."
        $hubStartArgs = @(
            ('"' + (Join-Path $Th10Dir "services\hub_server.py") + '"'),
            "--bind", $Bind,
            "--port", "$HubPort",
            "--mqtt-host", $BrokerHost,
            "--mqtt-port", "$MqttPort",
            "--mqtt-ca", ('"' + $CaFile + '"'),
            "--db", ('"' + $DbFile + '"'),
            "--audit", ('"' + $AuditLog + '"'),
            "--decision-log", ('"' + $DecisionLog + '"'),
            "--insecure-http",
            "--greenhouse-wifi", $wifiAddress,
            "--tunnel-https-port", "8461",
            "--cert", ('"' + $CertFile + '"'),
            "--key", ('"' + $KeyFile + '"')
        )
        $hubProc = Start-Process -FilePath $PythonExe -ArgumentList $hubStartArgs -PassThru -NoNewWindow
        $probe = @'
import ssl, sys, urllib.request
try:
    r = urllib.request.urlopen("https://127.0.0.1:8461/login.html", context=ssl.create_default_context(cafile=sys.argv[1]), timeout=2)
    sys.exit(0 if r.headers.get("X-TH10-Profile") == "greenhouse-mqtt" else 1)
except Exception:
    sys.exit(1)
'@
        $hubDeadline = (Get-Date).AddSeconds(25)
        $hubReady = $false
        do {
            if ($hubProc.HasExited) { throw "Hub da dung voi ma loi $($hubProc.ExitCode)." }
            $prevEap = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            $probe | & $PythonExe - $CaFile 2>$null
            $probeExit = $LASTEXITCODE
            $ErrorActionPreference = $prevEap
            if ($probeExit -eq 0) {
                $hubReady = $true
            } else {
                Start-Sleep -Milliseconds 300
            }
        } until ($hubReady -or (Get-Date) -gt $hubDeadline)
        if (-not $hubReady) { throw "Hub chua san sang tai https://127.0.0.1:8461/." }
        try {
            $publicUrl = (& $tunnelScript -UrlOnly | Select-Object -Last 1)
            if ($publicUrl -and $publicUrl.Trim() -match '^https://') {
                $publicUrl = $publicUrl.Trim()
                $tunnelStartedByMe = $true
                Write-Host "Link web co dinh (PC & dien thoai): $publicUrl/" -ForegroundColor Cyan
                Write-Host "Link du phong local: $fieldUrl" -ForegroundColor DarkGray
                Start-Process "$publicUrl/"
            } else {
                throw "Khong nhan duoc link tunnel hop le."
            }
        } catch {
            Write-Host "Khong bat duoc link co dinh: $($_.Exception.Message)" -ForegroundColor Yellow
            Write-Host "Dang mo link local du phong: $fieldUrl" -ForegroundColor Yellow
            Start-Process $fieldUrl
        }
        while (-not $hubProc.HasExited) {
            Start-Sleep -Milliseconds 300
        }
        $hubProc.WaitForExit()
        if ($hubProc.ExitCode -ne 0) { throw "Hub da dung voi ma loi $($hubProc.ExitCode)." }
    } else {
        & $PythonExe @hubArgs
        if ($LASTEXITCODE -ne 0) { throw "Hub da dung voi ma loi $LASTEXITCODE." }
    }
} finally {
    if ($tunnelStartedByMe) {
        try { & $tunnelScript -Stop | Out-Null } catch {}
    }
    if ($hubProc -and -not $hubProc.HasExited) {
        Stop-Process -Id $hubProc.Id -ErrorAction SilentlyContinue
    }
    if ($ingestProc -and -not $ingestProc.HasExited) {
        Write-Host "Dang dung bo thu SQLite da node..." -ForegroundColor Yellow
        Stop-Process -Id $ingestProc.Id -ErrorAction SilentlyContinue
    }
}
