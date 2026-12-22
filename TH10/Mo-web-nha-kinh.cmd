@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_system.ps1" -GreenhouseWeb -InsecureHttp -HubPort 8061
if errorlevel 1 pause
