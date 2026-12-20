# Hướng dẫn triển khai lại từ đầu hệ thống tích hợp TH10

Chạy các lệnh dưới đây từ thư mục gốc `E:\PTUDIOT\Code_thuc_hanh` bằng **Windows PowerShell 5.1** hoặc **PowerShell 7**.

## 1. Chuẩn bị môi trường

- Phần mềm cần có: Python 3.11+, PlatformIO CLI, Docker Desktop và Git for Windows (kèm OpenSSL).
- Cài thư viện Python (hoặc dùng trực tiếp môi trường có sẵn `TH5\.venv\Scripts\python.exe`):

```powershell
python -m pip install -r TH10/requirements.txt
```

## 2. Tạo CA, chứng chỉ TLS có SAN và 4 tài khoản MQTT riêng (`TH8`)

Xem địa chỉ IPv4 Wi-Fi hiện tại của máy chạy Broker (`ipconfig`), sau đó sinh bộ chứng chỉ `SAN` cho cả IP LAN lẫn `127.0.0.1` / `localhost`:

```powershell
python TH10/broker/provision.py 172.16.51.0 127.0.0.1 localhost
```

Lệnh trên tạo thư mục `TH10/broker/private/` *(đã nằm trong `.gitignore`, tuyệt đối không commit lên Git)* gồm `ca.crt`, `server.crt` (chứa cả `IP:` và `DNS:` trong SAN), `server.key` và `passwords` băm cho 4 tài khoản: `node01`, `node02`, `ingest-service`, `control-service`.

## 3. Tạo `secrets.h` và nạp firmware cho ESP32 trên mô hình nhà kính

1. Đặt biến môi trường Wi-Fi và mật khẩu node trong phiên PowerShell rồi sinh tự động 2 tệp `secrets.h` (đã nằm trong `.gitignore`):

```powershell
$env:WIFI_SSID = "Ten_WiFi_2.4GHz"
$env:WIFI_PASSWORD = "Mat_khau_WiFi"
$env:TH8_PW_NODE01 = "Mat_khau_node01"
$env:TH8_PW_NODE02 = "Mat_khau_node02"
python TH10/scripts/make_secrets.py 172.16.51.0
```

2. Nạp cấu hình điều khiển chính **`node01_tls`** (đọc DHT11 qua Arduino Uno I²C `0x08`, điều khiển dải LED công suất `GPIO 13/12`, khóa bơm an toàn `GPIO 17/15`, FSM Bài 3, MQTT TLS cổng `8883` — giữ nút **BOOT** ~2 giây khi hiện `Connecting....`):

```powershell
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -d TH10/firmware -e node01_tls -t upload --upload-port COM3
```

3. *(Tùy chọn khi kiểm chứng vai `node02` chịu lỗi / ngủ sâu trên mô hình)* Nạp `node02_buffer_tls` (đệm RAM 64 mẫu + LWT) hoặc `node02_deepsleep_tls` (Deep Sleep 20s + RTC):

```powershell
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -d TH10/firmware -e node02_buffer_tls -t upload --upload-port COM3
```

## 4. Khởi chạy trọn bộ hệ thống bằng một lệnh

```powershell
powershell -ExecutionPolicy Bypass -File .\TH10\scripts\start_system.ps1 -BrokerHost 172.16.51.0
```

Script tự động:
1. Yêu cầu nhập ẩn mật khẩu `ingest-service`, `control-service` và 2 Bearer token (`operator`, `admin` tối thiểu 24 ký tự) nếu chưa đặt trong biến môi trường.
2. Khởi chạy container Mosquitto TLS + ACL ở cổng `8883` (`TZ=Asia/Ho_Chi_Minh`).
3. Khởi chạy bộ thu đa node `TH5/ingest_service.py` (`--topic "sv23110186/+/telemetry"`) ghi vào SQLite WAL `TH10/data/greenhouse.db`.
4. Khởi chạy máy chủ trung tâm `TH10/services/hub_server.py` phục vụ Dashboard 3D tại `https://127.0.0.1:8443/` (hoặc thêm `-InsecureHttp -HubPort 8060` nếu muốn mở nhanh `http://127.0.0.1:8060/` trên trình duyệt cục bộ không cảnh báo chứng chỉ tự ký, trong khi MQTT vẫn mã hóa TLS `8883`).

## 5. Kiểm tra tự động tầng phần mềm

```powershell
TH5\.venv\Scripts\python.exe TH10/scripts/verify_e2e.py
```
