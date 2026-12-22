@echo off
setlocal
set "pio=%USERPROFILE%\.platformio\penv\Scripts\pio.exe"
if not exist "%pio%" set "pio=pio"
echo Cam ESP32 node01 qua USB va dong Serial Monitor truoc khi nap.
"%pio%" device list
if errorlevel 1 goto failed
set "port="
set /p "port=Cong USB cua ESP32 (vi du COM3, Enter de huy): "
if not defined port exit /b 0
powershell.exe -NoProfile -Command "if ($env:port -notmatch '^COM[0-9]+$') { exit 1 }"
if errorlevel 1 goto failed
"%pio%" run -d "%~dp0firmware" -e node01_tls -t upload --upload-port "%port%"
if errorlevel 1 goto failed
echo Da nap xong node01. Mo Mo-web-nha-kinh.cmd de xem du lieu.
pause
exit /b 0
:failed
echo Chua nap thanh cong. Kiem tra cong USB ESP32 va thong bao o tren.
pause
exit /b 1
