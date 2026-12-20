# Ma trận phân quyền RBAC và MQTT Topic ACL (TH08)

## 1. Phân quyền tầng ứng dụng HTTPS API (`access_api.py`)

Máy chủ chạy trên **HTTPS (TLS 1.2+)** tại cổng `8443`, xác thực Bearer token bằng băm một chiều `SHA-256` kết hợp so sánh hằng thời gian `hmac.compare_digest` (không lưu token dạng rõ trong bộ nhớ đối chiếu, không ghi header `Authorization` ra log). Mọi yêu cầu hợp lệ và bị từ chối đều được ghi kiểm toán vào `logs/access.jsonl` theo múi giờ Việt Nam (`UTC+07:00`).

| Endpoint | Quyền nội bộ | Chưa xác thực | Vận hành (`operator`) | Quản trị (`admin`) |
| --- | --- | :---: | :---: | :---: |
| `GET /api/telemetry` | `telemetry.read` | `401 Unauthorized` | `200 OK` | `200 OK` |
| `GET /api/history?minutes=15\|30\|60` | `history.read` | `401 Unauthorized` | `200 OK` | `200 OK` |
| `GET /api/state` | `state.read` | `401 Unauthorized` | `200 OK` | `200 OK` |
| `GET /api/commands`, `GET /api/commands/{id}` | `command.read` | `401 Unauthorized` | `200 OK` | `200 OK` |
| `POST /api/commands` (`START` / `STOP` / `RESET`) | `command.send` | `401 Unauthorized` | `202 Accepted` / `409` | `202 Accepted` / `409` |
| `PUT /api/mode`, `POST /api/mode` (`manual` / `auto`) | `mode.write` | `401 Unauthorized` | **`403 Forbidden`** | `200 OK` |
| `POST /api/thresholds` (`start_temp`, `stop_temp`) | `thresholds.write` | `401 Unauthorized` | **`403 Forbidden`** | `200 OK` |

- **Lý do tách vai:** Nhân viên trực nhà kính (`operator`) cần theo dõi vi khí hậu và bật/tắt cơ cấu chấp hành khi thao tác tại chỗ, nhưng **không được tự ý đổi chế độ tự động hoặc nới ngưỡng nhiệt độ bảo vệ** (`mode.write`, `thresholds.write`) — các thay đổi cấu hình hệ thống này chỉ thuộc về `admin`.

---

## 2. Phân quyền theo Topic trên MQTT Broker (`broker/acl.conf`)

Broker Mosquitto tắt hoàn toàn kết nối ẩn danh (`allow_anonymous false`), chỉ mở cổng **TLS `8883`** và cấp mật khẩu riêng cho từng thực thể theo nguyên tắc **đặc quyền tối thiểu (least privilege)**:

| Danh tính MQTT (`username`) | Vai trò thành phần | Quyền `write` (Publish) | Quyền `read` (Subscribe) | Hành vi bị Broker chặn |
| --- | --- | --- | --- | --- |
| `node01` | Node điều khiển nhà kính (FSM an toàn Bài 3 + nhận lệnh Bài 6) | `sv23110186/node01/telemetry`<br>`sv23110186/node01/ack` | `sv23110186/node01/cmd` | Tự phát lệnh lên `.../cmd`; ghi giả mạo sang `sv23110186/node02/*` |
| `node02` | Node chuyên đo / đệm / deep sleep (Bài 9) | `sv23110186/node02/telemetry`<br>`sv23110186/node02/status` | *(Không có quyền đọc)* | Phát lệnh điều khiển `.../node01/cmd`; đọc lén lệnh hoặc dữ liệu của `node01` |
| `ingest-service` | Dịch vụ thu nhận lưu SQLite WAL (Bài 5) | *(Không có quyền ghi)* | `sv23110186/+/telemetry`<br>`sv23110186/node01/telemetry`<br>`sv23110186/node02/telemetry` | Phát lệnh điều khiển `.../cmd` hoặc ghi đè dữ liệu cảm biến |
| `control-service` | Dịch vụ điều khiển & luật tự động (Bài 6–8) | `sv23110186/node01/cmd` | `sv23110186/node01/telemetry`<br>`sv23110186/node01/ack`<br>`sv23110186/node02/status` | Ghi giả mạo bản tin đo `.../telemetry` hoặc giả mạo `.../ack` |

---

## 3. Nhận diện mối đe dọa và ranh giới tin cậy của hệ thống

- **Mối đe dọa cụ thể:** Một thiết bị lạ dùng chung mạng Wi-Fi phòng thí nghiệm nghe lén lưu lượng TCP thuần (cổng `1883`) để lấy cắp mật khẩu MQTT hoặc dùng tài khoản của một node cảm biến phụ (`node02`) đã bị lộ để publish trực tiếp `{"cmd":"START"}` vào `sv23110186/node01/cmd` nhằm kích hoạt tải công suất trái phép.
- **Tác động nếu không bảo vệ:** Cơ cấu chấp hành (đèn/quạt/tải công suất nhà kính) bị bật ngoài ý muốn hoặc dữ liệu cảm biến bị tiêm giá trị giả làm bộ luật tự động (Bài 7) ra quyết định sai.
- **Ranh giới hệ thống và điểm kiểm soát:**
  1. **Ranh giới mạng Wi-Fi không tin cậy → Broker (`8883/TLS`):** Mã hóa toàn bộ payload và mật khẩu bằng TLS 1.2+; ESP32 và các dịch vụ Python đều ghim chứng chỉ gốc `ca.crt` và kiểm khớp IP/tên miền trong `Subject Alternative Name (SAN)`.
  2. **Ranh giới danh tính thiết bị tại Broker (`acl.conf`):** Kể cả khi `node02` hoặc `ingest-service` bị chiếm quyền, Mosquitto chặn ngay mọi lệnh `PUBLISH` vào `sv23110186/node01/cmd`.
  3. **Ranh giới người dùng → Ứng dụng điều khiển (`8443/HTTPS`):** `access_api.py` kiểm tra vai trò trước khi chuyển lệnh tới `control-service` và lưu vết kiểm toán vào `logs/access.jsonl`.
  4. **Chốt chặn vật lý cuối tại Node (`node01`):** Ngay cả khi có lệnh hợp lệ từ `control-service`, `SafetyTask` trên ESP32 vẫn kiểm tra tuổi mẫu cảm biến (`<= 7000 ms`), khóa lỗi `FAULT` và giới hạn thời gian chạy tối đa (`5000 ms`).
