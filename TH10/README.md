# Bài 10 — Hoàn thiện và bảo vệ hệ thống Nhà kính IoT tích hợp

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

Hệ thống **TH10** tích hợp end-to-end toàn bộ kết quả từ **TH2 đến TH9** trên mô hình nhà kính vật lý (`FARM_HOUSE`): thu thập cảm biến DHT11 không chặn qua Arduino Uno I²C `0x08` (`TH2`), máy trạng thái an toàn trên ESP32 kèm khóa bơm an toàn (`TH3`), truyền thông MQTT tách luồng FreeRTOS (`TH4`), lưu bền SQLite WAL chống trùng đa node (`TH5`), giao diện giám sát web và điều khiển có `cmd_id`/ACK (`TH6`), luật tự động hysteresis nhiệt độ (`TH7`), phân quyền RBAC + ACL + TLS cổng `8883`/`8443` (`TH8`) và đệm mất mạng gửi bù + LWT + Deep Sleep + sao lưu kiểm toàn vẹn SQLite (`TH9`).

## File trong thư mục TH10

- [diagrams/](diagrams/README.md) — 5 sơ đồ PlantUML và bản xuất SVG theo kiến trúc hiện tại: chức năng, triển khai, trình tự dữ liệu, trình tự lệnh và máy trạng thái an toàn.
- [RUN.md](RUN.md) và [eval/](eval/README.md) — chỉ mục hướng dẫn tái lập, script kiểm thử và minh chứng kỹ thuật.
- [SETUP.md](SETUP.md) & [HUONG_DAN_DEMO_NGHIEM_THU.md](HUONG_DAN_DEMO_NGHIEM_THU.md) — hướng dẫn triển khai lại từ đầu và kịch bản từng bước chạy nghiệm thu trực tiếp trên mô hình nhà kính.
- [firmware/](firmware/platformio.ini) — dự án PlatformIO hợp nhất 3 cấu hình nạp kế thừa `TH6` và `TH9`: `node01_tls` (đọc Uno `0x08`, điều khiển bơm `GPIO17/15`, dải đèn `GPIO12`, FSM an toàn và TLS), `node02_buffer_tls` (đệm RAM 64 mẫu + LWT + TLS) và `node02_deepsleep_tls` (Deep Sleep 20s + RTC + giữ chân GPIO an toàn).
- [broker/](broker/mosquitto.conf) & [docker-compose.yml](docker-compose.yml) — Mosquitto TLS 1.2 (`8883`, `TZ=Asia/Ho_Chi_Minh`), [broker/acl.conf](broker/acl.conf) tách quyền 4 tài khoản và [broker/provision.py](broker/provision.py) sinh CA/SAN/mật khẩu (khóa riêng trong `broker/private/` đã loại khỏi Git).
- [services/hub_server.py](services/hub_server.py) & [dashboard/](dashboard/index.html) — máy chủ trung tâm HTTPS/RBAC (`operator` vs `admin`), Dashboard web đa node (`node01`/`node02`), vòng lệnh–ACK, luật tự động `TH7`, sao lưu trực tuyến SQLite `TH9` (`/api/backup`) và ghi audit log JSONL; thu nhận đa node dùng trực tiếp `../TH5/ingest_service.py` với wildcard `sv23110186/+/telemetry`.
- [scripts/start_system.ps1](scripts/start_system.ps1), [scripts/make_secrets.py](scripts/make_secrets.py) & [scripts/verify_e2e.py](scripts/verify_e2e.py) — khởi chạy trọn bộ hệ thống bằng một lệnh PowerShell (tương thích cả PowerShell 5.1 và 7), sinh `secrets.h` không lộ khóa lên Git và tự kiểm tích hợp phần mềm.
- [demo_log/](demo_log/README.md) — thư mục minh chứng gồm log và dữ liệu runtime đã lưu, kết quả kiểm thử phần mềm được phân biệt theo nguồn gốc.
- [test_summary.md](test_summary.md) — bảng tổng hợp kết quả kiểm thử xuyên tầng và các giới hạn hệ thống.
- [extension/](extension/README.md) — hồ sơ mở rộng cá nhân **Edge Computing: lập lịch tưới và phục hồi**; thử nghiệm AIoT trước đây vẫn có trong thư mục.
- [SETUP_PI.md](SETUP_PI.md) & [scripts/start_edge.py](scripts/start_edge.py) — chuẩn bị chạy Broker, bộ thu, Hub và lịch tưới trên Raspberry Pi; giữ nguyên firmware.

## Ma trận tích hợp TH2 → TH9 trong TH10

| Bài | Vai trò trong TH10 | Thành phần tương ứng |
| --- | --- | --- |
| TH2 | Đọc DHT11 không chặn qua Uno I²C `0x08`, gắn cờ `temp_valid`/`hum_valid` | `common/uno_i2c.h`, `TH6/firmware` (`sensorTask`), `TH9/firmware` |
| TH3 | Máy trạng thái an toàn `STOPPED/RUNNING/RESTING/FAULT`, tự dừng theo giới hạn chạy `3–300s`, ưu tiên lỗi đầu vào và `STOP` | `common/fsm_safety.h`, `uno_dht::safePumpOff()` trong `node01_tls` |
| TH4 | Tách luồng cảm biến / an toàn / MQTT qua hàng đợi FreeRTOS | `TH6/firmware/src/main.cpp` |
| TH5 | Lưu bền SQLite WAL đa node, chống trùng `(device_id, boot_id, seq)`, truy vấn & CSV | `TH5/ingest_service.py` (`sv23110186/+/telemetry`), `TH5/th5_common.py` |
| TH6 | Giao diện giám sát web, biểu đồ số đo, vòng lệnh `cmd_id` + ACK / timeout / late ACK | `dashboard/`, `services/hub_server.py`, `TH6/api/server.py` |
| TH7 | Luật tự động hysteresis (`≥32°C` bật, `≤30°C` tắt), bàn giao độc quyền Thủ công/Tự động | `TH7/rule/rule_engine.py` trong `services/hub_server.py` |
| TH8 | RBAC (`operator`/`admin`), audit log JSONL, MQTT ACL + TLS `8883` + HTTPS `8443` | `broker/`, `services/hub_server.py`, `node01_tls` |
| TH9 | Đệm RAM 64 mẫu + gửi bù + LWT + Deep Sleep + Sao lưu SQLite `SHA-256` | `node02_*`, `services/hub_server.py` (`POST /api/backup`), `TH9/backup_restore.py` |

## 5.1 Kết quả demo end-to-end

- **Kịch bản và hướng dẫn thực thi buổi Demo Day:** thực hiện theo đúng trình tự tại [HUONG_DAN_DEMO_NGHIEM_THU.md](HUONG_DAN_DEMO_NGHIEM_THU.md); sau phiên demo trực tiếp trên mô hình nhà kính chung, chép các tệp log phiên chạy vào [demo_log/](demo_log/README.md).
- **Luồng số đo (`DHT11 Uno 0x08 → ESP32 TLS 8883 → Mosquitto ACL → TH5/ingest_service.py → SQLite WAL → Hub HTTPS 8443 → Dashboard web`):** Kỳ vọng số đo nhiệt độ/độ ẩm thật cập nhật mỗi `3s`, phân biệt rõ `fresh` (`≤30s`) và `stale` (`>30s`), chống trùng theo `(device_id, boot_id, seq)`. Đã xác nhận các thành phần phần cứng thật tại `TH8` (`node01` TLS `27.0–27.1°C, 45%`) và `TH9` (`node02` TLS `27.0°C, 45–46%`), cùng kiểm thử tích hợp tại `scripts/verify_e2e.py`.
- **Luồng lệnh có ACK & phân quyền RBAC (`operator` vs `admin`):** Kỳ vọng không token bị chặn `401`; `operator` gửi `START`/`STOP` nhận `202 pending` → khớp `ACK` từ ESP32 chuyển sang `confirmed` (bơm `RUNNING`, `STOPPED` hoặc `RESTING` tùy lệnh và thời gian nghỉ), nhưng gọi `PUT /api/mode`, `POST /api/thresholds` hoặc `POST /api/backup` bị chặn `403 forbidden`; `admin` gọi cả 3 API quản trị nhận `200 OK`; toàn bộ ghi vào `logs/access_*.jsonl` và `logs/decisions_*.jsonl`.
- **Tình huống sự cố & phục hồi:** Kỳ vọng ngắt node khi gửi lệnh chuyển sang `expired` sau `5s` (`ack_timeout`) và không tự chạy lệnh cũ khi node lên lại; `FAULT ON` khóa cứng đầu ra tới khi `RESET`; `node02` mất Wi-Fi `120s` phát `LWT` sau `~22s` và gửi bù đủ `40/40` mẫu (`lost=0, duplicate=0`); sao lưu trực tuyến `POST /api/backup` trả về `PRAGMA integrity_check = ok` kèm mã băm `SHA-256`.

**Minh chứng hiện có:** [log và CSV đã lưu ngày 01/12/2026](demo_log/evidence-index.md), [kiểm thử tích hợp phần mềm](demo_log/software-e2e.json), [kiểm thử lịch tưới](demo_log/schedule-simulation.json), [MQTT thật và ESP32 giả lập](demo_log/mqtt-loopback-simulation.json), và [tổng hợp các kết quả đã kiểm chứng](test_summary.md). Phần nghiệm thu trực tiếp toàn hệ và phần mở rộng trên Raspberry Pi vẫn chờ phiên chạy trên nhà kính, sẽ ghi riêng kết quả thực tế, ngày thử, cấu hình và mã commit.

## 5.2 Giới hạn và hướng mở rộng cá nhân — bắt buộc

- **Các giới hạn hiện hữu của hệ thống tích hợp:** trình bày chi tiết tại Mục 2 của [test_summary.md](test_summary.md) (chưa có cảm biến lưu lượng vật lý xác nhận đầu ra cơ học, phụ thuộc đồng bộ NTP cho CA nội bộ, giới hạn `64 mẫu / 192 giây` của bộ đệm RAM khi mất điện hoặc đứt mạng kéo dài).
- **Điều khiển tại biên và lập lịch tưới** — [IrrigationPolicy](services/irrigation.py) sử dụng cùng luồng MQTT/ACK, cơ chế an toàn ESP32 và SQLite hiện có. Lịch hằng ngày (UTC+7), chống chạy lặp và lịch sử được lưu bền; quyền quản lý dành cho Admin, Operator vẫn có thể dừng bơm. Xem [phạm vi và kiểm thử](extension/EDGE_SCHEDULING.md) và [triển khai trên Pi](SETUP_PI.md).

## 5.3 Phần tự thực hiện và nguồn kế thừa

- **Phần kế thừa từ các bài thực hành trước (`TH2–TH9`):** giao thức đọc Uno I²C & khóa bơm an toàn `common/uno_i2c.h`, máy trạng thái an toàn `common/fsm_safety.h`, bộ kiểm định và thu nhận SQLite WAL `TH5/th5_common.py` + `TH5/ingest_service.py`, dịch vụ vòng lệnh `TH6/api/server.py`, bộ luật trễ nhiệt `TH7/rule/rule_engine.py`, công cụ sinh CA/SAN `TH8/broker/provision.py` và cơ chế đệm/sao lưu `TH9/`. Ngoại vi LCD/còi trong `common/greenhouse_peripherals.h` kế thừa từ mã mẫu giảng viên. Thư viện sử dụng được khai báo trong `platformio.ini` và `requirements.txt`.
- **Phần tích hợp và hiệu chỉnh trực tiếp trong `TH10`:**
  1. Hợp nhất 3 môi trường firmware (`node01_tls`, `node02_buffer_tls`, `node02_deepsleep_tls`) trong [firmware/platformio.ini](firmware/platformio.ini) với cờ `-DTH9_UNO_SENSOR` và đồng bộ giờ `time.google.com` tương thích phần cứng mô hình nhà kính thật.
  2. Kết nối máy chủ trung tâm [services/hub_server.py](services/hub_server.py) (HTTPS `8443` + RBAC + RuleEngine + Online Backup `/api/backup` + theo dõi LWT đa node) với Dashboard web ([dashboard/](dashboard/index.html)), cập nhật đồng bộ 5 sơ đồ kiến trúc ([diagrams/](diagrams/02_deployment.puml)) và hoàn thiện script khởi chạy [scripts/start_system.ps1](scripts/start_system.ps1) tương thích Windows PowerShell 5.1.
  3. **Quyết định thiết kế tiêu biểu có thể bảo vệ:** Giữ cơ chế an toàn trực tiếp tại ESP32 (`SafetyTask` 20 ms, giới hạn thời gian chạy, thời gian nghỉ và khóa `FAULT` độc lập với máy chủ). Bộ luật và phân quyền đặt tại Hub. Khi triển khai lịch tưới trên Pi, sử dụng lại cơ chế lệnh/ACK, lưu lịch bằng SQLite và giữ nguyên firmware. Đưa cả `IP:<addr>` và `DNS:<addr>` vào `SAN` để ESP32 và Python xác minh chứng chỉ TLS.
- **Khai báo hỗ trợ:** Codex/AI được sử dụng để hỗ trợ phân tích yêu cầu, chỉnh sửa một phần mã tích hợp và lập lịch tưới, chuẩn bị script triển khai, kiểm thử phần mềm, sơ đồ và tài liệu. Sinh viên lựa chọn hướng mở rộng, thực hiện các thao tác và thu minh chứng trên mô hình theo các bài đã học, có trách nhiệm kiểm tra và giải thích sản phẩm. Phần kiểm chứng Pi thật chỉ được ghi nhận sau khi trực tiếp thực hiện.
- **Commit tham chiếu:** `033a044` (tích hợp và phần mở rộng TH10), `cda06e3` (TH9), `d4b760f` (TH8). Mã commit/tag nghiệm thu cuối sẽ được ghi khi nộp trên SV20.
