# Kịch bản Chạy & Bảo vệ Nghiệm thu TH10 (Demo Day Cheat-Sheet)

Tài liệu này hướng dẫn từng bước để bạn tự mở hệ thống, demo trực tiếp trước giảng viên trên **mô hình nhà kính thật (`COM3`)** và thu log vào `TH10/demo_log/`.

---

## Bước 0 — Kiểm tra nhanh trước khi cắm điện (30 giây)

1. Mở **Docker Desktop** (đợi biểu tượng cá voi xanh chạy ổn định).
2. Cắm nguồn **12V** cho mô hình nhà kính và cáp USB ESP32 vào cổng **`COM3`**.
3. Kiểm tra địa chỉ IPv4 Wi-Fi của laptop:
   ```powershell
   ipconfig | Select-String "IPv4"
   ```
   - Nếu IP vẫn là **`172.16.51.0`** (mạng `"VJU Office"` hiện tại): **không cần tạo lại chứng chỉ**, toàn bộ chứng chỉ TLS và 3 bản firmware của `TH10` đã được biên dịch sẵn sàng!
   - *(Chỉ khi đổi sang mạng Wi-Fi khác làm đổi IP laptop, xem **Phụ lục A** ở cuối file này).*

---

## Bước 1 — Nạp firmware `node01_tls` của TH10 lên nhà kính (`COM3`)

*(Hiện tại ESP32 đang giữ firmware `deep_sleep_node` ở cuối bài TH9, nên trước khi demo bạn nạp lại `node01_tls` của TH10 nhé)*:

```powershell
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -d E:\PTUDIOT\Code_thuc_hanh\TH10\firmware -e node01_tls -t upload --upload-port COM3
```
> Giữ nút **BOOT** khoảng 2 giây khi thấy `Connecting....` rồi thả ra.

---

## Bước 2 — Khởi chạy trọn bộ Broker TLS + Bộ thu SQLite + Dashboard 3D bằng 1 lệnh

Mở PowerShell tại `E:\PTUDIOT\Code_thuc_hanh` và chạy script cục bộ đã cấu hình sẵn trên máy của bạn:

```powershell
powershell -ExecutionPolicy Bypass -File E:\PTUDIOT\Code_thuc_hanh\TH10\scripts\run_demo_local.ps1
```

*(Script này đã nằm trong `.gitignore` nên không lộ mật khẩu lên Git; nó tự tắt broker bài cũ nếu đang chiếm cổng `8883`, bật `th10-broker-1`, bật `TH5/ingest_service.py` thu đa node và mở `hub_server.py`)*.

Mở trình duyệt vào địa chỉ:
- **HTTPS chuẩn (khuyên dùng để chứng minh đủ TLS):** `https://127.0.0.1:8443/` *(bấm **Advanced → Proceed to 127.0.0.1** vì dùng CA nội bộ tự ký)*.
- Hai mã Bearer Token để dán vào ô đăng nhập trên góc phải Dashboard sẽ được in sẵn trên cửa sổ PowerShell lúc chạy lệnh:
  - **Token Vận hành (`operator`):** dùng để xem số đo & bật/tắt cơ cấu, đồng thời chứng minh bị chặn `403`.
  - **Token Quản trị (`admin`):** dùng để đổi chế độ Tự động, chỉnh ngưỡng nhiệt độ và bấm Sao lưu SQLite.

---

## Bước 3 — Kịch bản Demo 3 luồng bắt buộc trước giảng viên (5–7 phút)

### Phần 1: Demo Luồng số đo xuyên tầng (`DHT11 → Uno 0x08 → LCD 16x2 0x27 & ESP32 TLS 8883 → SQLite WAL → Dashboard`)
1. Quan sát trực tiếp trên **màn hình LCD 16x2 (`0x27`)** của nhà kính:
   - Dòng 1 hiện trạng thái bơm & mạng: **`BOM:DUNG  TLS:OK`**
   - Dòng 2 hiện số đo trực tiếp: **`T:27.1C  H:45%`**
2. Dán **Token `operator`** vào ô **Mã truy cập phiên** trên thanh đầu trang Dashboard → bấm **Đăng nhập**.
3. Chỉ cho giảng viên thấy:
   - Nhãn trên cùng chuyển xanh **`Kết nối MQTT sẵn sàng`** + **`Dữ liệu trực tiếp`**, nhiệt độ & độ ẩm cập nhật mỗi `3 giây` khớp với màn hình LCD trên nhà kính.
   - Hà hơi nhẹ vào DHT11 trong nhà kính 5–10 giây → số đo trên cả **LCD 16x2** lẫn **biểu đồ toàn khung trên Dashboard** cùng tăng lên.

### Phần 2: Demo Vòng lệnh có `cmd_id` + ACK (Máy bơm an toàn + Đèn + Còi) và Phân quyền RBAC (`401 / 403 / 200`)
1. **Đang ở vai `operator`:**
   - **Máy bơm tưới theo FSM an toàn (`GPIO 17/15` PWM + `LED Xanh GPIO 27` & `LED Đỏ GPIO 26`):**
     - Mặc định **Hạn chạy tối đa** đang để **`30s`** (có thể chọn nhanh **`5s` · `15s` · `30s` · `60s` · `120s`** hoặc nhập bất kỳ từ `3–300 giây`):
     - Có thể nhập **Công suất bơm** trực tiếp từ `10–100%`; mặc định **`75%`**.
     - Có thể nhập **Thời gian nghỉ theo FSM** từ `0–300 giây`; mặc định **`6 giây`**. Sau khi bơm dừng hoặc hết hạn, ESP32 chuyển sang trạng thái nghỉ và chặn bật lại cho đến khi hết thời gian nghỉ.
       - **Bật/Tắt chủ động tùy ý:** Để mốc `30s`–`120s`, bấm **`💧 Bật bơm`** → bảng lệnh chuyển `Chờ xác nhận` → **`Đã xác nhận` (`confirmed`)**; máy bơm chạy êm (mồi 100% 300ms + PWM 75%), **LED Xanh (`GPIO 27`)** sáng và LCD báo **`BOM:CHAY  TLS:OK`**. Muốn tắt lúc nào chỉ cần bấm **`■ Tắt bơm`** là ngắt ngay.
       - **Demo tự ngắt bảo vệ khi quá giờ (Ca 2 Bài 3):** Bấm chọn mốc **`5s`** → bấm **`💧 Bật bơm`** và không bấm tắt → đúng `5 giây` sau ESP32 tự ngắt bơm về `STOPPED` (`BOM:DUNG`).
     - *(Khi giả lập lỗi cảm biến `FAULT ON`)*: Máy bơm & LED Xanh **ngắt tắt ngay lập tức**, **LED Đỏ (`GPIO 26`) bật sáng**, Còi kêu cảnh báo và LCD hiện **`BOM:LOI!`**; sau khi hết lỗi (`FAULT OFF`), bấm **`↺ Mở khóa lỗi`** để về `STOPPED`.
   - **Đèn chiếu sáng nhà kính độc lập (`GPIO 12` — không bị tắt theo bơm):**
     - Bấm **`💡 Bật sáng`** (sáng liên tục), **`✦ Nhấp nháy`** (nháy chu kỳ `500ms`) và **`○ Tắt đèn`** — mỗi lệnh đều có `cmd_id` và `ACK confirmed`.
   - **Còi báo & Âm thanh (`GPIO 21` — không chặn vòng an toàn):**
     - Bấm **`🔔 Tiếng bíp`** hoặc **`🎵 Phát nhạc`** → còi phát tiếng bíp / giai điệu *Jingle Bells* không chặn; bấm **`🔇 Tắt âm`** để ngắt ngay.
   - **Chứng minh chặn sai quyền (`403 Forbidden`):** Vẫn giữ mã `operator`, bấm thử chuyển sang **Tự động** hoặc **Sao lưu ngay** → máy chủ chặn ngay với **HTTP `403`** và ghi vào `TH10/logs/access_*.jsonl`.
2. **Đổi sang vai `admin`:**
   - Nhập **Token `admin`** trên thanh đầu trang → bấm **Đăng nhập** → chuyển sang **Tự động** và chỉnh ngưỡng bật/tắt (ví dụ đặt tạm `Ngưỡng tắt = 25`, `Ngưỡng bật = 26`, hạn chạy `5s` để thấy máy bơm tự kích chạy khi nhiệt độ `~27°C ≥ 26°C` rồi tự ngắt!), sau đó trả lại ngưỡng `30 / 32` và chế độ **Thủ công**.
   - Bấm nút **Sao lưu ngay (`POST /api/backup`)** → trả về **`200 OK`**, `integrity = ok` và hiện mã băm `SHA-256` của bản sao lưu SQLite trong `TH10/backups/`.

### Phần 3: Demo Tình huống Sự cố & Phục hồi an toàn
Chọn 1 trong 2 tình huống cực nhanh và an toàn tuyệt đối cho thiết bị:
- **Cách A — Hết hạn chờ ACK (`ack_timeout = 5s`) & Chống chạy lệnh cũ:**
  1. Tạm rút cáp nguồn/USB của ESP32 (hoặc giữ nút `EN` reset giữ nguyên) để node offline.
  2. Trên Dashboard bấm **Bật (`START`)** → lệnh hiện `Chờ ACK`, không bao giờ báo thành công giả; đúng **5 giây** sau tự chuyển sang **`expired` (`ack_timeout`)** và sau `30 giây` Dashboard cảnh báo **`Dữ liệu đã cũ` (`stale`)**.
  3. Cắm lại nguồn cho ESP32 → node kết nối lại TLS trong `~2 giây`, đèn LED **vẫn tắt an toàn (`STOPPED`)**, không thực thi lại lệnh cũ!
- **Cách B — Đệm mất mạng 120s gửi bù `node02` (nếu giảng viên yêu cầu xem trực tiếp `node02`):**
  1. Nạp `node02_buffer_tls`: `C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -d E:\PTUDIOT\Code_thuc_hanh\TH10\firmware -e node02_buffer_tls -t upload --upload-port COM3`
  2. Trên Dashboard chọn dropdown thiết bị sang **`node02`** → thấy số đo `node02` và trạng thái `online: true`.
  3. Mở Serial Monitor `115200` gõ chữ `o` → sau `~22s` Dashboard nhận `LWT` `online: false (lwt)`, sau `120s` node tự nối lại và đổ bù toàn bộ `40` mẫu không mất mẫu nào.

---

## Bước 4 — Lưu log gốc vào `TH10/demo_log/` sau khi chạy thử / nghiệm thu

Sau khi nhấn `Ctrl + C` dừng `run_demo_local.ps1`, chạy lệnh sau để chép bộ log mới nhất vào `TH10/demo_log/` (không chứa bất kỳ mật khẩu hay token nào):

```powershell
Copy-Item (Get-ChildItem E:\PTUDIOT\Code_thuc_hanh\TH10\logs\ingest_*.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName E:\PTUDIOT\Code_thuc_hanh\TH10\demo_log\ingest_demo.jsonl -Force
Copy-Item (Get-ChildItem E:\PTUDIOT\Code_thuc_hanh\TH10\logs\access_*.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName E:\PTUDIOT\Code_thuc_hanh\TH10\demo_log\access_demo.jsonl -Force
Copy-Item (Get-ChildItem E:\PTUDIOT\Code_thuc_hanh\TH10\logs\decisions_*.jsonl | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName E:\PTUDIOT\Code_thuc_hanh\TH10\demo_log\decisions_demo.jsonl -Force
```

---

## Phụ lục A — Nếu lên phòng thi Wi-Fi đổi sang tên khác hoặc IP laptop thay đổi

Giả sử trên lớp `ipconfig` cho địa chỉ IP mới của laptop là `192.168.1.50` và Wi-Fi tên `"Lab_IoT"`:
1. Xóa chứng chỉ cũ và tạo chứng chỉ SAN mới cho IP mới:
   ```powershell
   docker compose -f E:\PTUDIOT\Code_thuc_hanh\TH10\docker-compose.yml down
   Remove-Item -Recurse -Force E:\PTUDIOT\Code_thuc_hanh\TH10\broker\private
   $env:TH8_PW_NODE01="th8_node01_23110186_sec!"; $env:TH8_PW_NODE02="th8_node02_23110186_sec!"; $env:TH8_PW_INGEST_SERVICE="th8_ingest_23110186_sec!"; $env:TH8_PW_CONTROL_SERVICE="th8_control_23110186_sec!"
   E:\PTUDIOT\Code_thuc_hanh\TH5\.venv\Scripts\python.exe E:\PTUDIOT\Code_thuc_hanh\TH10\broker\provision.py 192.168.1.50 127.0.0.1 localhost
   ```
2. Cập nhật `secrets.h` mới và nạp lại `node01_tls`:
   ```powershell
   $env:WIFI_SSID="Lab_IoT"; $env:WIFI_PASSWORD="MatKhauWiFiPhongThi"
   E:\PTUDIOT\Code_thuc_hanh\TH5\.venv\Scripts\python.exe E:\PTUDIOT\Code_thuc_hanh\TH10\scripts\make_secrets.py 192.168.1.50
   C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -d E:\PTUDIOT\Code_thuc_hanh\TH10\firmware -e node01_tls -t upload --upload-port COM3
   ```
3. Chạy hệ thống với IP mới:
   ```powershell
   powershell -ExecutionPolicy Bypass -File E:\PTUDIOT\Code_thuc_hanh\TH10\scripts\run_demo_local.ps1 -BrokerHost 192.168.1.50
   ```
