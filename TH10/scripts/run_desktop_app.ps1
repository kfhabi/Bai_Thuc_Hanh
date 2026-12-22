<#
.SYNOPSIS
    Khoi chay Ung dung Desktop Native (Python Tkinter) ket noi HTTPS TLS 1.2 + RBAC toi Hub TH10.
.EXAMPLE
    .\TH10\scripts\run_desktop_app.ps1 -Role admin
.EXAMPLE
    .\TH10\scripts\run_desktop_app.ps1 -Role operator -Url https://127.0.0.1:8443
#>
param(
    [ValidateSet("admin", "operator", "none")]
    [string]$Role = "admin",
    [string]$Url = "https://127.0.0.1:8443"
)

$ErrorActionPreference = "Stop"
$Th10Dir = Split-Path -Parent $PSScriptRoot
$RepoDir = Split-Path -Parent $Th10Dir
$PythonExe = @(
    (Join-Path $Th10Dir ".venv\Scripts\python.exe"),
    (Join-Path $RepoDir "TH5\.venv\Scripts\python.exe")
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $PythonExe) { $PythonExe = "python" }

$DefaultOpToken = if ($env:TH10_OPERATOR_TOKEN) { $env:TH10_OPERATOR_TOKEN } else { "op_token_23110186_greenhouse_th10!" }
$DefaultAdToken = if ($env:TH10_ADMIN_TOKEN) { $env:TH10_ADMIN_TOKEN } else { "ad_token_23110186_greenhouse_th10!" }

$Token = switch ($Role) {
    "admin"    { $DefaultAdToken }
    "operator" { $DefaultOpToken }
    default    { "" }
}

$CaFile = Join-Path $Th10Dir "broker\private\ca.crt"
$AppArgs = @(
    (Join-Path $Th10Dir "clients\desktop_app.py"),
    "--url", $Url
)
if (Test-Path $CaFile) {
    $AppArgs += @("--ca", $CaFile)
}
if ($Token) {
    $AppArgs += @("--token", $Token)
}

Write-Host "Dang mo Ung dung Desktop Native TH10 (Role=$Role, Hub=$Url)..." -ForegroundColor Cyan
& $PythonExe @AppArgs
