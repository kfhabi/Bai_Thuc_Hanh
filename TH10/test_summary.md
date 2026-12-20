# Tổng hợp kiểm thử và giới hạn hệ thống TH10

> Ghi chú trung thực: Bảng dưới đây phân biệt rõ kết quả **đã kiểm chứng trên phần cứng mô hình nhà kính thật ở TH2–TH9**, **kiểm thử tích hợp phần mềm tự động (`scripts/verify_e2e.py`)**, và **các log sẽ thu trực tiếp trong phiên Demo Day tích hợp (`demo_log/`)**.

## 1. Bảng kiểm thử tích hợp end-to-end

| STT | Hạng mục (Bài gốc) | Cách kiểm chứng | Kỳ vọng | Trạng thái hiện tại | Bằng chứng / Nơi lưu log |
| --- | --- | --- | --- | --- | --- |
| 1 | Thu nhận đa node SQLite WAL & chống trùng (TH5) | Thu đồng thời `node01` và `node02` qua `TH5/ingest_service.py --topic "sv23110186/+/telemetry"`, gửi lặp cùng `(boot_id, seq)` | `inserted` → `duplicate`, giữ toàn vẹn sau restart | Đã đạt trên nhà kính (`TH5/TH8/TH9`) + Đạt `verify_e2e.py` | [TH5](../TH5/README.md), [log TH5](../TH5/logs/), [kiểm thử TH10](demo_log/software-e2e.json) |
| 2 | Hiển thị số đo & cảnh báo dữ liệu cũ (TH6) | Kiểm tra mẫu mới (`≤30s` → `fresh`) và khi ngắt node quá `30s` (`stale`) | Phân biệt rõ `Dữ liệu mới` và `Dữ liệu đã cũ` trên API & Dashboard | Đã đạt `verify_e2e.py` + sẵn sàng Demo Day | `dashboard/`, `services/hub_server.py`, `demo_log/` |
| 3 | Vòng lệnh `cmd_id` → `pending` → `confirmed` / `expired` (TH6) | Gửi `START`/`STOP` tới `node01` đang online và khi tắt/ngắt node | Chỉ báo thành công sau ACK khớp `cmd_id`; quá `5s` báo `expired` (`ack_timeout`) | Đã đạt trên nhà kính (`TH6/TH8`) + Đạt `verify_e2e.py` | `../TH8/log_allowed.txt`, `logs/decisions_*.jsonl` |
| 4 | Luật tự động hysteresis & bàn giao độc quyền (TH7) | Đổi sang `auto`, thử gửi `START` thủ công, kiểm ngưỡng `≥32°C`/`≤30°C` và giới hạn chạy được cấu hình | Chặn `START` thủ công (`409 mode_conflict`), cho phép `STOP` khẩn cấp | Đã đạt trên nhà kính (`TH7`) + Đạt `verify_e2e.py` | `../TH7/decision_log.txt`, `logs/decisions_*.jsonl` |
| 5 | Phân quyền RBAC & Audit log (TH8) | Không token (`401`), `operator` gọi `PUT /api/mode`, `POST /api/thresholds`, `POST /api/backup` (`403`), `admin` gọi (`200`) | Chặn tuyệt đối phía server, ghi đủ audit log `UTC+07:00` không lộ token | Đã đạt trên nhà kính (`TH8`) + Đạt `verify_e2e.py` | `../TH8/access_log.txt`, `logs/access_*.jsonl` |
| 6 | TLS cổng `8883` + kiểm SAN + ACL broker (TH8) | ESP32 nối TLS `setCACert`; thử sai CA, sai hostname `wrong.invalid` và 4 ca publish trái ACL | Từ chối bắt tay TLS sai chứng chỉ/tên miền; Mosquitto ghi `Denied PUBLISH` | Đã đạt trên Docker + nhà kính (`TH8`) | `../TH8/log_allowed.txt`, `../TH8/log_denied.txt` |
| 7 | Đệm mất mạng 120s gửi bù + LWT & Deep Sleep 3 chu kỳ (TH9) | Gõ `o` trên Serial `node02` trong `120s`; nạp `node02_deepsleep_tls` chạy 3 chu kỳ `20s` | `40/40` mẫu (`lost=0, duplicate=0`), phát LWT sau `~21.6s`; `rtc_seq=1→2→3`, `ram_seq=0` | Đã đạt trên nhà kính (`TH9`) | `../TH9/loss_table.md`, `../TH9/log_deepsleep.txt` |
| 8 | Sao lưu SQLite WAL trực tuyến & kiểm toàn vẹn (TH9) | `admin` gọi `POST /api/backup` trên Dashboard hoặc chạy `TH9/backup_restore.py` | `PRAGMA integrity_check = ok`, khớp số dòng & mã băm `SHA-256` | Đã đạt trên dữ liệu thật (`TH9`) + Đạt `verify_e2e.py` | `../TH9/restore_log.txt`, `backups/`, `logs/decisions_*.jsonl` |

## 2. Giới hạn đã biết & Mối đe dọa còn tồn tại

1. **Chưa có cảm biến phản hồi cơ học / dòng tải vật lý:** Bản tin `ACK` từ `node01` xác nhận kết quả xử lý điều khiển tại vi điều khiển, chưa đo trực tiếp cường độ sáng hay lưu lượng dòng chảy vật lý ở bơm (`GPIO17/15`). Thanh mực nước trên Bản sao số 3D được gắn nhãn `MÔ PHỎNG` và không tham gia luật điều khiển.
2. **Phụ thuộc đồng bộ NTP khi dùng chứng chỉ TLS nội bộ:** ESP32 cần truy cập máy chủ NTP (`time.google.com` / `time.cloudflare.com`) lúc khởi động để có giờ thực kiểm hạn chứng chỉ `ca.crt`/`server.crt`; nếu mạng nội bộ chặn hoàn toàn UDP `123` ra Internet và chưa dựng NTP nội bộ, node sẽ dừng chờ giờ an toàn thay vì bỏ kiểm chứng chỉ.
3. **Bộ đệm RAM của `node02` hữu hạn (`64` mẫu $\approx 192\,\text{giây}$) và khả biến:** Khi đứt mạng vượt quá `192 giây`, các mẫu mới sẽ bị bỏ theo chính sách giữ FIFO đầu sự cố; nếu mất nguồn cứng trong lúc đang offline, dữ liệu nằm trên RAM sẽ mất.
4. **Quy mô ghi đồng thời của SQLite WAL:** Bộ thu `TH5/ingest_service.py` ghi telemetry, Hub đọc số đo và ghi các bảng lịch tưới/trạng thái điều khiển. Độ trễ ghi trung bình `~5.8 ms` là kết quả phép thử TH5 trước đó; chưa có số đo tải tương ứng trên Pi. Nếu mở rộng nhiều node cần kiểm thử lại khả năng ghi đồng thời và xem xét hệ quản trị CSDL phù hợp.

## 3. Kiểm thử phần mở rộng lập lịch tưới (Windows, 18/12/2026)

`verify_schedule.py`: đạt 11 nhóm kiểm thử, gồm các điều kiện an toàn, quyền truy cập, lưu lịch, xử lý ACK và khôi phục sau restart. `verify_edge_mqtt.py`: đạt thử nghiệm Mosquitto thật trên loopback với ESP32 giả lập; một START tới node sau 432 ms, 18 bản tin được lưu, hoàn tất lượt tưới 3 giây và không gửi lặp START khi khởi động lại Hub. Chưa kiểm thử trên Pi hoặc nhà kính thật. Chi tiết và lệnh chạy lại tại [extension/EDGE_SCHEDULING.md](extension/EDGE_SCHEDULING.md).

## 4. Kiểm thử bổ sung trước khi triển khai Pi

- Ngày 19/12/2026: [kiểm thử tích hợp](demo_log/software-e2e.json) đạt 7 nhóm, [kiểm thử lịch tưới](demo_log/schedule-simulation.json) đạt 11 nhóm. [Thử nghiệm MQTT loopback](demo_log/mqtt-loopback-simulation.json) ghi nhận 21 mẫu, một START sau 291 ms, lượt tưới hoàn tất và không lặp START khi khởi động lại Hub. ESP32 là node giả lập.
- Ngày 20/12/2026: chạy lại mã nguồn trên Windows, kiểm thử tích hợp 7/7, lập lịch 11/11, TH5 4/4. MQTT loopback với Mosquitto thật và ESP32 giả lập ghi nhận 10 mẫu, một START sau 480 ms, phục hồi chế độ Theo lịch và không lặp lệnh.
- Chuẩn bị bộ triển khai ngoại tuyến ARM64: image Mosquitto 2.1.4 đã nạp và chạy trên Docker Desktop bằng giả lập ARM64 với TLS/ACL hiện có; hai tài khoản dịch vụ xác thực thành công, kết nối ẩn danh và mật khẩu sai bị từ chối. Docker Engine 29.10.2 và Compose 5.8.1 ARM64 đã chạy kiểm tra phiên bản trong container Debian ARM64 ngắt mạng; gói iptables cho Bookworm/Trixie cài từ tệp cục bộ, không tải dữ liệu mạng. Đây là kiểm thử chuẩn bị trên máy tính. Việc khởi chạy Docker daemon bằng systemd, kernel/netfilter, Wi-Fi, ESP32 và cơ cấu chấp hành trên Raspberry Pi thật còn phải xác minh.
- Biên dịch lại bằng PlatformIO Core 6.2.0: `TH10/firmware`, môi trường `node01_tls`, thành công (RAM 46.700/327.680 B, Flash 945.841/1.310.720 B); `uno_dht`, môi trường `uno`, thành công (RAM 409/2.048 B, Flash 7.096/32.256 B). Không nạp firmware vào thiết bị trong lần kiểm tra này.

Độ trễ 432, 291 và 480 ms là kết quả từng lượt thử riêng trong môi trường loopback. Chúng chưa phải phép đo trên nhà kính thực tế.
