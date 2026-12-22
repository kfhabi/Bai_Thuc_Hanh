# TH04 - Hướng dẫn thực hiện cá nhân

Đào Phương Linh - MSSV 23110186. Một người tự thực hiện toàn bộ bài.

Thiết bị bạn đã xác nhận: ESP32, DHT11, DHT22 và bơm chìm 5 V. Bắt đầu bằng
DHT11 để dùng lại cấu hình TH2; DHT22 có thể thay thế khi đổi đúng loại trong code.
Chưa xác nhận module mưa, relay/driver bơm hoặc máy B.
Dựng broker trước không phụ thuộc các thông tin còn thiếu này.

Tài liệu này hướng dẫn thao tác, không phải báo cáo kết quả. Chưa có log đo TH4 thật.
Code `src/main.cpp` hiện có vẫn là bản cũ: số đo giả lập, chưa có task/queue,
reconnect chặn và có thông tin Wi-Fi trong mã. Cần sửa firmware ở bước 4 trước
khi thu minh chứng. Các file broker mới chưa được chạy vì chưa tìm thấy Docker CLI.

## 1. Chuẩn bị

- Máy A: máy Windows hiện tại, chạy Docker Desktop và broker Mosquitto.
- ESP32: kết nối Wi-Fi 2,4 GHz, cùng mạng LAN với máy A.
- Máy B: máy khác trong cùng mạng để subscribe và thu log. Bạn tự vận hành cả hai máy.
- Cảm biến nhiệt độ/độ ẩm và cảm biến mưa thật. Xác nhận loại module trước khi đấu dây.
- Có thể dùng lại LED/nút TH3 làm tải thử và thao tác kiểm tra FSM.

Theo cấu hình TH2, DHT11 DATA ở GPIO14. GPIO34 trước đó đọc biến trở;
không đổi tên dữ liệu biến trở thành mưa. Theo TH3, LED thử GPIO26,
START GPIO27, STOP GPIO25. Đây là thông tin từ code, cần đối chiếu mạch thực tế.
Không nối tín hiệu 5 V trực tiếp vào GPIO ESP32; kiểm tra điện áp đầu ra module mưa.
Bơm cần nguồn đúng điện áp và relay/MOSFET/driver phù hợp; không cấp bơm trực tiếp
từ GPIO hoặc chân 3V3 ESP32. Chưa xác định mạch điều khiển thì dùng LED tải thử.
Không suy ra chân điều khiển bơm chỉ từ hằng số GPIO5 trong code TH4 cũ.

Cài Docker Desktop cho Windows theo tài liệu chính thức:
https://docs.docker.com/desktop/setup/install/windows-install/
Chọn backend WSL 2 nếu được hỏi, dùng Linux containers, mở Docker Desktop.
Nếu trình cài yêu cầu WSL hoặc khởi động lại, làm theo rồi mở PowerShell mới.

Kiểm tra trong PowerShell:

```powershell
docker version
docker compose version
```

Đạt: `docker version` có phần Server, Compose trả về phiên bản.
Nếu chỉ có Client hoặc lỗi kết nối daemon, Docker Engine chưa sẵn sàng.

## 2. Dựng broker và tài khoản

Các file đã chuẩn bị:

- `docker-compose.yml`: Mosquitto 2.0.22, port TCP 1883.
- `mosquitto/config/mosquitto.conf`: bắt buộc đăng nhập, lưu dữ liệu, xuất log.
- `scripts/setup_broker.ps1`: tạo/cập nhật tài khoản bằng cách nhập mật khẩu ẩn.
- `.gitignore`: bỏ qua `secrets/`, `include/secrets.h`, `.env` và môi trường cục bộ.

Chạy trong PowerShell:

```powershell
Set-Location 'E:\PTUDIOT\Code_thuc_hanh\TH4'
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_broker.ps1
```

Khi hỏi mật khẩu, nhập mật khẩu MQTT do bạn tự chọn hai lần; ký tự không hiện ra.
Username mặc định là `sv23110186`. Đây là tài khoản MQTT, độc lập với mật khẩu Wi-Fi.
Script dùng Docker để tạo `secrets/passwd` chứa hash rồi chạy broker.
Lần đầu Docker tải image nên cần Internet.

Kiểm tra:

```powershell
docker compose ps
docker compose logs --tail 30 broker
```

Đạt: service `broker` đang chạy, có ánh xạ port 1883, log không báo lỗi
đọc password file hay port đang bị chiếm. Trạng thái Restarting là chưa đạt.
Nếu lỗi bind mount, kiểm Docker Desktop có quyền đọc thư mục trên ổ E:.

Lấy IPv4 Wi-Fi của máy A bằng:

```powershell
ipconfig
```

Ghi lại IPv4 của card đang kết nối, ví dụ `192.168.1.20` chỉ là minh họa.
ESP32 và máy B phải dùng IPv4 thật của máy A, không dùng `localhost`, `127.0.0.1`
hay địa chỉ nội bộ container. Mạng Wi-Fi có chức năng cách ly thiết bị có thể chặn kết nối.

Trên máy B dùng PowerShell kiểm tra:

```powershell
Test-NetConnection IP_THAT_CUA_MAY_A -Port 1883
```

Đạt: `TcpTestSucceeded : True`. Thay `IP_THAT_CUA_MAY_A` trước khi chạy.
Nếu thất bại, kiểm IPv4, Docker và firewall. Trên mạng lab riêng mà bạn tin cậy,
có thể tạo rule TCP 1883 chỉ cho LAN, profile Private, trong PowerShell Administrator:

```powershell
New-NetFirewallRule -DisplayName 'TH4 MQTT LAN' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 1883 -Profile Private -RemoteAddress LocalSubnet
```

Rule này chỉ cần tạo trên máy A và không cần mở port trên router.

## 3. Chốt topic và thử broker trước

Topic telemetry dùng cho cá nhân:

```text
sv23110186/node01/telemetry
```

Nếu giữ chức năng điều khiển, dùng thêm `sv23110186/node01/cmd` và
`sv23110186/node01/events`. Không dùng client ID giống nhau trên ESP32 và máy quan sát.

Trên máy B có thể dùng MQTT Explorer để kiểm nhanh:

- Protocol: MQTT/TCP; host là IPv4 máy A; port 1883; TLS tắt cho lab này.
- Username: `sv23110186`; password: mật khẩu vừa tạo.
- Subscribe topic nêu trên. Gửi một bản tin thử bằng chính công cụ vào topic
  `sv23110186/node01/diagnostic` để kiểm broker.

Bản tin thử broker không phải minh chứng cảm biến. Log 10 phút chỉ thu sau khi
firmware đọc cảm biến thật. Dashboard `index.html` hiện có không phải hạng mục bắt buộc;
ưu tiên hoàn thành đường truyền ESP32 -> broker -> máy B trước.

## 4. Sửa firmware theo kiến trúc task/queue

Đây là bước cần triển khai tiếp sau khi đã xác nhận phần cứng. Không nạp bản
`main.cpp` hiện tại rồi coi đó là firmware đạt đề.

Giữ platform như TH2/TH3 (`espressif32@6.13.0`) để dùng cùng Arduino-ESP32 2.x.
Thêm DHT sensor library và Adafruit Unified Sensor theo phiên bản TH2 vào `lib_deps`;
giữ PubSubClient và ArduinoJson. Đặt Serial 115200.

Chuyển Wi-Fi SSID/password và thông tin broker sang `include/secrets.h` cục bộ;
chỉ commit `include/secrets.example.h` chứa chỗ trống. Xóa literal mật khẩu khỏi
`main.cpp` trước khi commit. Chỉ thêm `.gitignore` chưa xóa được mật khẩu trong source.

Thiết kế đề xuất:

| Task | Việc thực hiện | Nhịp gợi ý |
|---|---|---|
| SensorTask | Đọc DHT11 và mưa, tạo Sample, đẩy queue telemetry | 3000 ms |
| MqttTask | Sở hữu WiFiClient/PubSubClient, reconnect, nhận queue và publish | loop mạng thường xuyên, mỗi mẫu gửi một lần |
| SafetyTask | Đọc nút, cập nhật FSM TH3, xuất GPIO an toàn | 20 ms; ưu tiên cao hơn task ứng dụng khác |

Sơ đồ thiết kế để vẽ lại thành `task_queue.png` sau khi code hoàn chỉnh:

```mermaid
flowchart LR
  Sensor[Cảm biến thật] --> Read[SensorTask - 3 giây]
  Read --> Q[Queue telemetry - 10 Sample]
  Q --> MQTT[MqttTask - core 0]
  MQTT --> Broker[Máy A - Mosquitto Docker]
  Broker --> Observer[Máy B - subscribe và lưu log]
  Button[Nút START và STOP] --> Safety[SafetyTask - core 1 - 20 ms]
  Safety --> FSM[FSM DỪNG / CHẠY / LỖI]
  FSM --> LED[LED tải thử]
```

Để task an toàn kiểm tra tình trạng dữ liệu cảm biến, dùng thêm snapshot được
bảo vệ ngắn hoặc queue trạng thái dài 1 với ghi đè/đọc không chờ. Không để task
an toàn chờ queue telemetry hoặc giữ mutex mà task MQTT có thể giữ khi kết nối.

Các API/chính sách cần có:

- `xQueueCreate(10, sizeof(Sample))`, kiểm tra cấp phát thành công.
- Tạo các task bằng `xTaskCreate()` hoặc `xTaskCreatePinnedToCore()`.
- SensorTask dùng `xQueueSend(queue, &sample, 0)`; nếu đầy, **bỏ mẫu mới**,
  tăng bộ đếm `dropped_total`. Đây là lựa chọn đề xuất, không phải chính sách duy nhất.
- SafetyTask dùng `vTaskDelayUntil()` với chu kỳ 20 ms; ghi nhận khoảng xử lý
  thực tế lớn nhất và số lần vượt hạn. Heartbeat khoảng 1 giây, log ngắn và có giới hạn.
- Chỉ SafetyTask được điều khiển tải. Callback MQTT chỉ chuyển yêu cầu vào queue
  lệnh riêng có giới hạn, không tự `digitalWrite()` tải.
- Chỉ MqttTask được gọi PubSubClient. Mỗi lần thử reconnect có timeout hữu hạn,
  thử lại theo nhịp; không dùng vòng busy-wait và không giữ khóa dữ liệu khi gọi mạng.
- Khi queue trống hoặc chưa tới lần thử reconnect, task MQTT phải yield/delay.
- Boot ở DỪNG; lỗi/STOP ưu tiên hơn START. Reset lỗi và mạng phục hồi không tự chạy tải.
- Có chế độ thử `MQTT_SLOW ON/OFF` hoặc build flag để chèn delay **riêng task MQTT**.
  Delay 8000 ms giữa các lần lấy mẫu đủ chậm so với producer 3000 ms.

Payload cần có `device_id`, thời gian có ý nghĩa rõ ràng, số đo/đơn vị và cờ chất lượng.
Thêm `seq`, `boot_id`, `queue_depth`, `dropped_total` để đối chiếu thí nghiệm.
Nếu dùng `uptime_ms`, ghi rõ đây là thời gian từ lúc boot, không gọi là Unix time.
Nếu đồng bộ NTP, khi chưa đồng bộ để thời gian epoch `null` và nêu trạng thái.
Mỗi kênh lỗi dùng `null` và cờ valid phù hợp, không ép lỗi thành số 0.
Phải mô tả loại tín hiệu mưa: ADC thô thì đơn vị là ADC count, không tự gọi là phần trăm mưa.

Nạp chương trình sau khi đã sửa và kiểm tra chân:

```powershell
Set-Location 'E:\PTUDIOT\Code_thuc_hanh\TH4'
& 'C:\Users\Dell\.platformio\penv\Scripts\pio.exe' run
& 'C:\Users\Dell\.platformio\penv\Scripts\pio.exe' device list
& 'C:\Users\Dell\.platformio\penv\Scripts\pio.exe' run -t upload --upload-port COMx
& 'C:\Users\Dell\.platformio\penv\Scripts\pio.exe' device monitor --port COMx --baud 115200
```

Thay `COMx` bằng cổng thực tế. Đạt: cảm biến trả số đo thật, máy B nhận đúng topic,
nút/FSM vẫn hoạt động. Chỉ chuyển sang thí nghiệm khi đường truyền này đã ổn.

## 5. Thu log MQTT ít nhất 10 phút trên máy B

Copy `scripts/capture_mqtt.py` và `scripts/requirements.txt` sang máy B,
cài Python nếu chưa có rồi mở terminal tại thư mục chứa `scripts/`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements.txt
.\.venv\Scripts\python.exe scripts/capture_mqtt.py --host IP_THAT_CUA_MAY_A --seconds 620 --out log_10min.txt
```

Script hỏi mật khẩu ẩn; không đưa mật khẩu vào dòng lệnh. Đồng hồ quan sát bắt đầu
sau khi broker xác nhận subscribe. Log JSON từng dòng chứa timestamp nhận, topic,
payload gốc, connect/disconnect và summary. Script không tạo số đo giả và không ghi đè file cũ.

Trong lượt này để chế độ MQTT bình thường, không chủ động dừng broker hay bật thử nghẽn.
Đối chiếu timestamp bản tin đầu/cuối (nên cách nhau ít nhất 600 giây), `seq`, `boot_id`,
số bản tin nhận và số lần mất kết nối. Chu kỳ 3 giây tương đương khoảng 200 bản tin
trong 600 giây; số chính xác phụ thuộc cửa sổ bắt đầu/kết thúc.
Sequence bị thiếu có thể do queue bỏ mẫu hoặc mạng; đối chiếu bộ đếm firmware,
không tự kết luận mọi khoảng thiếu là mất mạng. Đặt publish telemetry `retain=false`.

Nếu dùng Python cài từ Microsoft Store/Windows, lệnh có thể là `py` thay cho `python`.
Chạy `--help` để kiểm tra trước. Máy B dùng hệ điều hành khác cần thay đường dẫn venv phù hợp.

## 6. Thí nghiệm ngắt broker 30 giây

Làm thành lượt riêng. Mở thu log MQTT trên máy B với tên `log_disconnect_mqtt.txt`.
Trên máy A, đóng monitor khác rồi thu Serial ESP32:

```powershell
& 'C:\Users\Dell\.platformio\penv\Scripts\pio.exe' device monitor --port COMx --baud 115200 | Tee-Object -FilePath log_disconnect.txt
```

Mở terminal máy A khác ở thư mục TH4:

```powershell
Get-Date -Format o | Out-File disconnect_actions.txt -Append
docker compose stop -t 1 broker
Get-Date -Format o | Out-File disconnect_actions.txt -Append
Start-Sleep -Seconds 30
docker compose start broker
Get-Date -Format o | Out-File disconnect_actions.txt -Append
```

Trong 30 giây mất broker, thao tác nút START/STOP và quan sát LED, FSM/heartbeat.
Lưu mốc thao tác thực tế, thời gian phản hồi và log cho thấy task an toàn không bị treo.
Tiếp tục thu sau khi broker lên để thấy node tự reconnect và telemetry xuất hiện trở lại.
Dừng capture bằng Ctrl+C. Không mở hai chương trình cùng giữ một cổng COM.

Lưu thêm log broker nếu cần:

```powershell
docker compose logs --no-color --timestamps broker | Out-File broker_disconnect.txt -Encoding utf8
```

Heartbeat 1 giây chỉ chứng minh task vẫn sống; muốn kết luận chu kỳ kiểm tra 20 ms
được giữ phải có thống kê khoảng xử lý thực tế/max và các lần vượt hạn.

## 7. Thí nghiệm queue đầy

- Broker hoạt động bình thường; đây là lượt riêng so với log 10 phút.
- Thu Serial bằng lệnh monitor/`Tee-Object` ở trên, đổi tên thành `log_queue_full.txt`.
- SensorTask vẫn đọc mỗi 3 giây; bật chế độ thử MQTT chậm 8 giây.
- Quan sát độ sâu queue tăng tới 10. Chạy khoảng 90-120 giây hoặc đến khi
  quan sát được queue đầy và bộ đếm bỏ mẫu tăng; ghi đúng dữ liệu thực tế.
- Trong lúc nghẽn, nhấn STOP/START, kiểm FSM/LED và thời gian xử lý task an toàn.
- Tắt chế độ chậm; quan sát queue được tiêu thụ trở lại. Ghi số mẫu tạo, enqueue,
  bị bỏ, publish và queue còn lại nếu firmware có các bộ đếm này.
- Ghi rõ một mẫu đang nằm ở task MQTT không nằm trong số phần tử đang chờ trong queue.

Đạt: có log queue đầy và bỏ/giữ mẫu theo đúng chính sách đã chọn; tác vụ an toàn
vẫn phản hồi; không dùng delay ở toàn hệ để giả lập nghẽn.

## 8. Hoàn thiện repo và nộp

Các sản phẩm nằm trong thư mục TH4:

```text
TH4/
  docker-compose.yml
  mosquitto/config/mosquitto.conf
  firmware/                 # mã FreeRTOS và cấu hình build của bản đã thử
  topic_payload.md
  task_queue.png
  log_10min.txt
  log_disconnect.txt
  log_disconnect_mqtt.txt   # minh chứng bổ sung nếu có
  disconnect_actions.txt   # mốc thao tác thực tế
  log_queue_full.txt
  README.md
```

Hiện PlatformIO đang đặt `src/` và `platformio.ini` ở gốc TH4; đây là cách tổ chức
bản làm việc đang có. Trước khi nộp, đưa project đã hoàn thiện vào `firmware/`
để đúng mẫu đề, cập nhật đường dẫn trong README và build/nạp lại từ vị trí mới.
Nếu firmware có secrets cục bộ, khi chuyển thư mục phải giữ ignore cho đường dẫn
mới và chỉ commit bản cấu hình ví dụ. Không nhân bản hai bản firmware khác nhau rồi
không biết bản nào đã nạp để thu log.

README ghi họ tên, MSSV, hình thức Cá nhân, môi trường/phiên bản, cách dựng lại,
chu kỳ gửi và link file. Trả lời đầy đủ:

- 4.1: một payload thật trích đúng log và giải thích từng trường.
- 4.2: task/queue, kích thước, chính sách đầy, lý do task an toàn không chờ MQTT vô hạn.
- 4.3: mốc ngắt, bằng chứng task an toàn vẫn chạy và kết quả tự reconnect.
- 4.4: phần bản thân tự làm, commit/log; ghi đúng hỗ trợ đã nhận, gồm công cụ AI nếu có sử dụng.

Không điền sẵn kết quả đạt khi chưa chạy. Khi nộp repo chứa nhiều bài, đặt link
TH4 rõ ở README gốc để giảng viên tìm được.

Từ repo `E:\PTUDIOT\Code_thuc_hanh`, kiểm tra trước khi commit:

```powershell
git status --short
git check-ignore TH4/secrets/passwd TH4/include/secrets.h
git diff -- TH4
```

`git diff` không hiển thị nội dung file untracked; phải kiểm tra riêng các file
mới, đặc biệt `main.cpp`, trước khi stage. Sau khi chắc chắn đã bỏ mật khẩu literal,
stage riêng sản phẩm TH4, xem `git diff --cached` rồi commit và push. Không stage
các sửa đổi TH2/TH3 đang có chỉ để nộp TH4. Nếu trước đây đã commit bí mật thì
`.gitignore` không xóa nó khỏi lịch sử; cần xử lý bí mật đó riêng.

Nộp đúng một link repo cá nhân ở mục TH04 trên SV20, kiểm tra nội dung đã push
và quyền truy cập của người chấm.

## Tài liệu chính thức đối chiếu

- Docker Windows: https://docs.docker.com/desktop/setup/install/windows-install/
- Image và mount Mosquitto: https://hub.docker.com/_/eclipse-mosquitto
- Tài khoản Mosquitto: https://mosquitto.org/documentation/authentication-methods/
- Nhập mật khẩu và hash: https://mosquitto.org/man/mosquitto_passwd-1.html
- FreeRTOS ESP32: https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/freertos_idf.html
- Paho Python: https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html
