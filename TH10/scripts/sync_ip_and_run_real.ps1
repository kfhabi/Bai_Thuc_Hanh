<#
.SYNOPSIS
    Tu dong dong bo IP Wi-Fi hien tai cua Laptop vao chung chi TLS + ESP32 (COM3), tat Sandbox gia lap,
    va khoi chay he thong TH10 chay DU LIEU PHAN CUNG THAT 100%.
.EXAMPLE
    .\TH10\scripts\sync_ip_and_run_real.ps1
.EXAMPLE
    .\TH10\scripts\sync_ip_and_run_real.ps1 -ComPort COM3 -ForceUpload
#>
param(
    [string]$BrokerHost = "",
    [string]$ComPort = "COM3",
    [switch]$ForceUpload,
    [switch]$SkipUpload,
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

$PioExe = @(
    "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe",
    (Get-Command pio -ErrorAction SilentlyContinue).Source
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $PioExe) { $PioExe = "pio" }

# 0. Tu dong dung tien trinh Sandbox gia lap (run_sandbox_cross_platform.py) neu dang chay ngam
try {
    $sandboxProcs = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match "run_sandbox_cross_platform" }
    foreach ($proc in $sandboxProcs) {
        Write-Host "Dang tat tien trinh Sandbox mo phong cu (PID=$($proc.ProcessId))..." -ForegroundColor Yellow
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
} catch {}

# 1. Tu dong phat hien IPv4 Wi-Fi hien tai cua Laptop neu chua truyen -BrokerHost
if (-not $BrokerHost) {
    $wifiIp = Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias "Wi-Fi*" -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "169.254.*" -and $_.IPAddress -ne "127.0.0.1" } |
        Select-Object -First 1 -ExpandProperty IPAddress
    if (-not $wifiIp) {
        $wifiIp = (ipconfig | Select-String "IPv4" | ForEach-Object {
            if ($_ -match "(\d+\.\d+\.\d+\.\d+)") { $Matches[1] }
        } | Where-Object { $_ -notlike "172.31.*" -and $_ -ne "127.0.0.1" } | Select-Object -First 1)
    }
    if (-not $wifiIp) {
        throw "Khong tu nhan dien duoc IPv4 Wi-Fi. Hay truyen -BrokerHost <IP_CUA_BAN>."
    }
    $BrokerHost = $wifiIp
}

# 2. Dam bao Docker Desktop dang chay (can cho ca provision.py va Mosquitto TLS 8883)
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    $dockerDesktop = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $dockerDesktop) {
        Write-Host "Dang khoi dong Docker Desktop (doi ~15-30 giay)..." -ForegroundColor Yellow
        Start-Process -FilePath $dockerDesktop
        for ($i = 0; $i -lt 36; $i++) {
            Start-Sleep -Seconds 2
            docker info *> $null
            if ($LASTEXITCODE -eq 0) { break }
            Write-Host "." -NoNewline -ForegroundColor DarkGray
        }
        Write-Host ""
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Desktop chua san sang. Vui long mo Docker Desktop doi bao 'Engine running' roi chay lai!"
    }
}
$ErrorActionPreference = $prevEap

# 3. Kiem tra xem IP trong firmware hien tai co khac IP Wi-Fi hom nay khong
$currentFwHost = (& $PythonExe (Join-Path $PSScriptRoot "reprovision_current_ip.py") $BrokerHost --check-only).Trim()
Write-Host "IP Wi-Fi Laptop hien tai : $BrokerHost" -ForegroundColor Cyan
Write-Host "IP trong secrets.h cu    : $currentFwHost" -ForegroundColor Cyan

$needReprovision = ($currentFwHost -ne $BrokerHost)
if ($needReprovision) {
    Write-Host "=> Phat hien DHCP cap IP moi ($currentFwHost -> $BrokerHost)! Dang cap nhat chung chi TLS & secrets.h..." -ForegroundColor Yellow
    $ErrorActionPreference = "Continue"
    docker compose -f (Join-Path $Th10Dir "docker-compose.yml") down *> $null
    $ErrorActionPreference = "Stop"

    $env:TH10_INGEST_PASSWORD  = "th8_ingest_23110186_sec!"
    $env:TH10_CONTROL_PASSWORD = "th8_control_23110186_sec!"
    & $PythonExe (Join-Path $PSScriptRoot "reprovision_current_ip.py") $BrokerHost
    if ($LASTEXITCODE -ne 0) { throw "Cap nhat chung chi TLS cho IP $BrokerHost that bai." }
}

if (($needReprovision -or $ForceUpload) -and (-not $SkipUpload)) {
    Write-Host "=> Dang bien dich va nap firmware node01_tls len mach ESP32 qua cong $ComPort..." -ForegroundColor Green
    Write-Host "   (Neu thay 'Connecting....' keo dai, nhan giu nut BOOT tren ESP32 2 giay roi tha)" -ForegroundColor Yellow
    & $PioExe run -d (Join-Path $Th10Dir "firmware") -e node01_tls -t upload --upload-port $ComPort
    if ($LASTEXITCODE -ne 0) {
        throw "Nap firmware len $ComPort that bai! Hay dong Serial Monitor (neu dang mo) hoac kiem tra lai day cap USB."
    }
    Write-Host "=> Nap firmware thanh cong!" -ForegroundColor Green
}

# 4. Khoi chay Mosquitto TLS 8883 + Bo thu SQLite + Hub Server doc DU LIEU THAT
$demoArgs = @{ BrokerHost = $BrokerHost; Bind = "0.0.0.0" }
if ($InsecureHttp) { $demoArgs["InsecureHttp"] = $true }
& (Join-Path $PSScriptRoot "run_demo_local.ps1") @demoArgs
