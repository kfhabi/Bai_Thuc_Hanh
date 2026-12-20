# Bài 4 — Gửi dữ liệu qua MQTT

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

ESP32 trên **mô hình nhà kính** (`FARM_HOUSE`) đọc nhiệt độ – độ ẩm thật từ Arduino Uno I²C `0x08`, tách thành **3 tác vụ FreeRTOS** chạy song song trên 2 nhân kết hợp **4 hàng đợi có giới hạn**, gửi JSON lên Broker **Eclipse Mosquitto** chạy bằng Docker Compose trên PC (mạng `"VJU Office"`, xác thực tài khoản `allow_anonymous false`) và nhận lệnh điều khiển qua topic `cmd`.

## File trong repo này

- [docker-compose.yml](docker-compose.yml), [mosquitto/config/mosquitto.conf](mosquitto/config/mosquitto.conf), [scripts/setup_broker.ps1](scripts/setup_broker.ps1) — cấu hình Broker Docker Compose mở cổng `1883`, yêu cầu mật khẩu (`secrets/passwd` nằm ngoài Git).
- [firmware/](firmware/) — mã nguồn FreeRTOS cho ESP32 ([src/main.cpp](firmware/src/main.cpp), mẫu cấu hình [include/secrets.example.h](firmware/include/secrets.example.h)).
- [task_queue.png](task_queue.png) và [topic_payload.md](topic_payload.md) — sơ đồ kiến trúc task/queue và đặc tả topic/payload.
- **Minh chứng chạy trực tiếp trên mô hình nhà kính (28/11/2026, kết hợp đồng thời với `TH5`):**
  - [logs/greenhouse_mqtt_20261128_123821.txt](logs/greenhouse_mqtt_20261128_123821.txt) — log nhận bản tin từ nhà kính (bao gồm điều khiển `START/STOP` bật dải đèn LED nhà kính và xả hàng đợi sau khi nối lại).
  - [logs/greenhouse_serial_20261128_123821.txt](logs/greenhouse_serial_20261128_123821.txt) và [logs/greenhouse_broker_actions_20261128_123821.txt](logs/greenhouse_broker_actions_20261128_123821.txt) — log Serial chứng minh `SafetyTask` giữ nguyên chu kỳ `20 ms` và `telemetryQueue` (10 mẫu) đầy/bỏ mẫu mới khi dừng `th4-broker-1` 39 giây.
- **Minh chứng subscribe liên tục 10 phút & đối chiếu thêm:** [log_10min.txt](log_10min.txt) (`604 giây`, `203` bản tin JSON hợp lệ), [log_disconnect.txt](log_disconnect.txt), [log_queue_full.txt](log_queue_full.txt), [broker_actions.txt](broker_actions.txt).

## 4.1 Payload thực tế

ESP32 đọc số đo thật từ DHT11 qua Uno I²C `0x08` và publish JSON đến topic **`sv23110186/node01/telemetry`**. Dưới đây là bản tin thực tế trích từ [logs/greenhouse_mqtt_20261128_123821.txt](logs/greenhouse_mqtt_20261128_123821.txt) lúc `2026-11-28T12:38:26.358+07:00` (ngay khi nhà kính nhận lệnh `{"cmd":"START"}` qua `sv23110186/node01/cmd`):

```json
{
  "device_id": "node01",
  "boot_id": "e2f01f81e8eaa187",
  "seq": 138,
  "uptime": 414,
  "uptime_unit": "s",
  "temp_unit": "C",
  "hum_unit": "%",
  "temp": 28,
  "hum": 47,
  "temp_valid": true,
  "hum_valid": true,
  "rssi": -58,
  "ledR": 1,
  "state": "RUNNING",
  "safety_checks": 20701
}
```

- **Ý nghĩa từng trường:** `device_id` là mã node (`"node01"`); `boot_id` là mã phiên khởi động 16 ký tự hex kết hợp với số thứ tự mẫu `seq` ($\ge 1$, tăng mỗi kỳ đọc 3 giây kể cả khi mẫu bị bỏ do đầy queue); `uptime` là thời điểm lấy mẫu tính từ lúc boot theo đơn vị `uptime_unit = "s"`. `temp` và `hum` đi kèm đơn vị `temp_unit = "C"`, `hum_unit = "%"` và hai cờ chất lượng `temp_valid`, `hum_valid`. Khi cảm biến lỗi, firmware gửi **`"temp": null, "temp_valid": false`** (phân biệt hoàn toàn với giá trị đo hợp lệ bằng `0`). `rssi` là cường độ Wi-Fi (`dBm`), `ledR` (`0/1`) và `state` (`STOPPED/RUNNING/FAULT`) phản ánh trạng thái cơ cấu chấp hành, `safety_checks` là bộ đếm chu kỳ kiểm tra an toàn `20 ms`.
- **Đối chiếu lượt thu liên tục 10 phút ([log_10min.txt](log_10min.txt)):** Kéo dài **604 giây** (`20:04:31` → `20:14:35`), thu được **203 bản tin JSON hợp lệ** (`seq=1..208`, thiếu 5 mẫu `seq=7..11` trong 16 giây đầu lúc mạng ổn định kết nối, sau đó `seq=12..208` liên tục không rớt thêm mẫu nào).

## 4.2 Task và queue

Firmware tách thành **3 tác vụ FreeRTOS** chạy song song trên hai nhân của ESP32 và giao tiếp hoàn toàn không chặn (`timeout = 0`) qua **4 hàng đợi có giới hạn**:

![Sơ đồ task và queue của firmware ESP32](task_queue.png)

1. **`SensorTask` (Core 1, Priority 1, chu kỳ `3000 ms` bằng `vTaskDelayUntil`):** Đọc nhiệt độ/độ ẩm qua I²C `0x08` (`50 ms` timeout); ghi đè mẫu mới nhất vào **`latestSensorQueue` (kích thước `1`, chính sách `xQueueOverwrite`)** cho `SafetyTask`, đồng thời đẩy vào **`telemetryQueue` (kích thước `10`, FIFO)** cho `MqttTask`. **Chính sách khi `telemetryQueue` đầy:** không chờ (`ticksToWait = 0`), bỏ mẫu mới và tăng bộ đếm `dropped` (giữ nguyên 10 mẫu cũ hơn đang đợi gửi theo thứ tự thời gian).
2. **`SafetyTask` (Core 1, Priority 2 — cao nhất, chu kỳ `20 ms`):** Đọc `latestSensorQueue` và **`commandQueue` (kích thước `8` lệnh `START/RESET`, đầy thì từ chối lệnh mới)** với `ticksToWait = 0`; nhận lệnh khẩn `STOP` qua **Task Notification (`xTaskNotify`)** để dừng ngay cả khi `commandQueue` đầy; cập nhật **`statusQueue` (kích thước `1`, ghi đè)**. Khi `RUNNING` quá `5000 ms` tự tắt về `STOPPED`; khi dữ liệu cảm biến lỗi hoặc cũ quá `7000 ms` tự khóa về `FAULT`.
3. **`MqttTask` (Core 0, Priority 1):** Đảm nhiệm toàn bộ kết nối Wi-Fi và `PubSubClient` (`setSocketTimeout(2)`). Dùng `xQueuePeek()` xem mẫu đầu `telemetryQueue` và chỉ `xQueueReceive()` xóa khỏi hàng đợi sau khi `mqtt.publish()` thành công.

**Vì sao thời gian chờ của `SafetyTask` không được phụ thuộc vào MQTT?** Vì khi rớt Wi-Fi, mất điện Broker hoặc nghẽn TCP, hàm kết nối/gửi mạng có thể bị treo nhiều giây. Nếu gộp chung hoặc để `SafetyTask` chờ khóa/hàng đợi của `MqttTask`, cơ cấu công suất đang `RUNNING` sẽ không thể tắt đúng hạn timeout hay dừng khẩn cấp khi cảm biến lỗi. Trong thí nghiệm nghẽn hàng đợi ([log_queue_full.txt](log_queue_full.txt), `TH4_QUEUE_STRESS=1` làm bên gửi chậm `8000 ms`/mẫu), `telemetryQueue` đầy `10/10` và bỏ `21` mẫu nhưng `SafetyTask` vẫn giữ `max_gap_ms = 20 ms, late = 0`.

## 4.3 Kết quả thí nghiệm ngắt kết nối Broker

Trên mô hình nhà kính đang chạy thật ([logs/greenhouse_broker_actions_20261128_123821.txt](logs/greenhouse_broker_actions_20261128_123821.txt) & [logs/greenhouse_serial_20261128_123821.txt](logs/greenhouse_serial_20261128_123821.txt)):
- **Thời điểm ngắt và mở lại Broker:** Dừng chủ đích container `docker stop th4-broker-1` lúc **`12:39:34.050+07:00`** và khởi động lại `docker start th4-broker-1` lúc **`12:40:13.292+07:00`** (ngắt **39,24 giây**).
- **Bằng chứng `SafetyTask` không bị chặn & hàng đợi giới hạn hoạt động đúng:** Suốt 39,24 giây mất Broker (`MQTT connect failed: -2`), bộ đếm `SafetyTask` vẫn tăng đều đặn đúng 50 lần/giây từ `checks=24101` lên `checks=26101` (`max_gap_ms=21`, số lần trễ `late=2` không tăng thêm đơn vị nào trong suốt thời gian mất mạng). Cùng lúc đó, `telemetryQueue` tích lũy tuần tự từ `queue=1` (`seq=161`) đến đầy `queue=10` (`seq=170`) và bỏ đúng 4 mẫu vượt sức chứa (`seq=171..174`, `dropped=1..4`):
  ```text
  2026-11-28T12:40:02.326+07:00 > SENSOR seq=170 queue=10 dropped=0
  2026-11-28T12:40:05.326+07:00 > SENSOR seq=171 queue=10 dropped=1
  2026-11-28T12:40:14.252+07:00 > MQTT connect failed: -2
  2026-11-28T12:40:14.323+07:00 > SAFETY t_ms=522057 state=STOPPED checks=26101 max_gap_ms=21 late=2 reason=stop
  2026-11-28T12:40:14.325+07:00 > SENSOR seq=174 queue=10 dropped=4
  2026-11-28T12:40:14.465+07:00 > MQTT connected
  2026-11-28T12:40:17.318+07:00 > SENSOR seq=175 queue=1 dropped=4
  ```
- **Kết quả sau khi phục hồi:** Chỉ **1,17 giây** sau khi container Broker chạy lại (`12:40:14.465`), ESP32 tự kết nối lại thành công, đăng ký lại topic `cmd`, xả toàn bộ 10 mẫu lưu trong hàng đợi (`seq=161..170` trong khoảng `12:40:14.599`–`12:40:14.775` tại [logs/greenhouse_mqtt_20261128_123821.txt](logs/greenhouse_mqtt_20261128_123821.txt)) rồi tiếp tục gửi đều từ `seq=175`. *(Tương tự ở lượt thử trước trong [log_disconnect.txt](log_disconnect.txt), `SafetyTask` vẫn thực thi `START`, `STOP` và tự ngắt timeout 5s ngay trong lúc mất MQTT).*

## 4.4 Đóng góp cá nhân

Em trực tiếp dựng Broker Mosquitto bằng Docker Compose, cấu hình tài khoản/mật khẩu ngoài Git (`secrets/passwd`, `firmware/include/secrets.h`), vẽ sơ đồ `task_queue.png` trên Visual Paradigm, nạp firmware FreeRTOS lên mô hình nhà kính (`COM3`), thu log 10 phút (`log_10min.txt`), thử điều khiển `START/STOP` qua MQTT và thực hiện ngắt/mở lại container Broker để kiểm chứng phục hồi. Công cụ AI (ChatGPT / Antigravity) hỗ trợ rà soát đồng bộ driver cảm biến Uno `0x08`, khóa an toàn máy bơm và tổng hợp số liệu đối chiếu từ log thực tế.
