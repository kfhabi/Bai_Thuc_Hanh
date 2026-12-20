# Tổng hợp kiểm thử và giới hạn hệ thống TH10

> Ghi chú trung thực: Bảng dưới đây phân biệt rõ kết quả **đã kiểm chứng trên phần cứng mô hình nhà kính thật ở TH2–TH9**, **kiểm thử tích hợp phần mềm tự động (`scripts/verify_e2e.py`)**, và **các log sẽ thu trực tiếp trong phiên Demo Day tích hợp (`demo_log/`)**.

## 1. Bảng kiểm thử tích hợp end-to-end

| STT | Hạng mục (Bài gốc) | Cách kiểm chứng | Kỳ vọng | Trạng thái hiện tại | Bằng chứng / Nơi lưu log |
| --- | --- | --- | --- | --- | --- |
| 1 | Thu nhận đa node SQLite WAL & chống trùng (TH5) | Thu đồng thời `node01` và `node02` qua `TH5/ingest_service.py --topic "sv23110186/+/telemetry"`, gửi lặp cùng `(boot_id, seq)` | `inserted` → `duplicate`, giữ toàn vẹn sau restart | Đã đạt trên nhà kính (`TH5/TH8/TH9`) + Đạt `verify_e2e.py` | `../TH5/data/telemetry.db`, `scripts/verify_e2e.py`, `demo_log/` |
| 2 | Hiển thị số đo & cảnh báo dữ liệu cũ (TH6) | Kiểm tra mẫu mới (`≤30s` → `fresh`) và khi ngắt node quá `30s` (`stale`) | Phân biệt rõ `Dữ liệu mới` và `Dữ liệu đã cũ` trên API & Dashboard | Đã đạt `verify_e2e.py` + sẵn sàng Demo Day | `dashboard/`, `services/hub_server.py`, `demo_log/` |
| 3 | Vòng lệnh `cmd_id` → `pending` → `confirmed` / `expired` (TH6) | Gửi `START`/`STOP` tới `node01` đang online và khi tắt/ngắt node | Chỉ báo thành công sau ACK khớp `cmd_id`; quá `5s` báo `expired` (`ack_timeout`) | Đã đạt trên nhà kính (`TH6/TH8`) + Đạt `verify_e2e.py` | `../TH8/log_allowed.txt`, `logs/decisions_*.jsonl` |
| 4 | Luật tự động hysteresis & bàn giao độc quyền (TH7) | Đổi sang `auto`, thử gửi `START` thủ công, kiểm ngưỡng `≥32°C`/`≤30°C` và giới hạn chạy `5s` | Chặn `START` thủ công (`409 mode_conflict`), cho phép `STOP` khẩn cấp | Đã đạt trên nhà kính (`TH7`) + Đạt `verify_e2e.py` | `../TH7/decision_log.txt`, `logs/decisions_*.jsonl` |
| 5 | Phân quyền RBAC & Audit log (TH8) | Không token (`401`), `operator` gọi `PUT /api/mode`, `POST /api/thresholds`, `POST /api/backup` (`403`), `admin` gọi (`200`) | Chặn tuyệt đối phía server, ghi đủ audit log `UTC+07:00` không lộ token | Đã đạt trên nhà kính (`TH8`) + Đạt `verify_e2e.py` | `../TH8/access_log.txt`, `logs/access_*.jsonl` |
| 6 | TLS cổng `8883` + kiểm SAN + ACL broker (TH8) | ESP32 nối TLS `setCACert`; thử sai CA, sai hostname `wrong.invalid` và 4 ca publish trái ACL | Từ chối bắt tay TLS sai chứng chỉ/tên miền; Mosquitto ghi `Denied PUBLISH` | Đã đạt trên Docker + nhà kính (`TH8`) | `../TH8/log_allowed.txt`, `../TH8/log_denied.txt` |
| 7 | Đệm mất mạng 120s gửi bù + LWT & Deep Sleep 3 chu kỳ (TH9) | Gõ `o` trên Serial `node02` trong `120s`; nạp `node02_deepsleep_tls` chạy 3 chu kỳ `20s` | `40/40` mẫu (`lost=0, duplicate=0`), phát LWT sau `~21.6s`; `rtc_seq=1→2→3`, `ram_seq=0` | Đã đạt trên nhà kính (`TH9`) | `../TH9/loss_table.md`, `../TH9/log_deepsleep.txt` |
| 8 | Sao lưu SQLite WAL trực tuyến & kiểm toàn vẹn (TH9) | `admin` gọi `POST /api/backup` trên Dashboard hoặc chạy `TH9/backup_restore.py` | `PRAGMA integrity_check = ok`, khớp số dòng & mã băm `SHA-256` | Đã đạt trên dữ liệu thật (`TH9`) + Đạt `verify_e2e.py` | `../TH9/restore_log.txt`, `backups/`, `logs/decisions_*.jsonl` |

## 2. Giới hạn đã biết & Mối đe dọa còn tồn tại

1. **Chưa có cảm biến phản hồi cơ học / dòng tải vật lý:** Bản tin `ACK` từ `node01` xác nhận vi điều khiển đã chuyển trạng thái FSM và xuất mức logic ra chân điều khiển MOSFET (`GPIO13/12`), chưa đo trực tiếp cường độ sáng hay lưu lượng dòng chảy vật lý. Thanh mực nước trên Bản sao số 3D được gắn nhãn `MÔ PHỎNG` và không tham gia luật điều khiển.
2. **Phụ thuộc đồng bộ NTP khi dùng chứng chỉ TLS nội bộ:** ESP32 cần truy cập máy chủ NTP (`time.google.com` / `time.cloudflare.com`) lúc khởi động để có giờ thực kiểm hạn chứng chỉ `ca.crt`/`server.crt`; nếu mạng nội bộ chặn hoàn toàn UDP `123` ra Internet và chưa dựng NTP nội bộ, node sẽ dừng chờ giờ an toàn thay vì bỏ kiểm chứng chỉ.
3. **Bộ đệm RAM của `node02` hữu hạn (`64` mẫu $\approx 192\,\text{giây}$) và khả biến:** Khi đứt mạng vượt quá `192 giây`, các mẫu mới sẽ bị bỏ theo chính sách giữ FIFO đầu sự cố; nếu mất nguồn cứng trong lúc đang offline, dữ liệu nằm trên RAM sẽ mất.
4. **Quy mô ghi đồng thời của SQLite WAL:** Kiến trúc một tiến trình ghi (`TH5/ingest_service.py`) kết hợp nhiều kết nối đọc chỉ đọc (`mode=ro` từ `hub_server.py`) đáp ứng tốt quy mô phòng thí nghiệm và nhà kính vừa/nhỏ (trễ ghi trung bình `~5.8 ms`), nhưng cần chuyển sang TimescaleDB/PostgreSQL nếu mở rộng lên hàng nghìn node.

## 3. Kiểm thử phần mở rộng lập lịch tưới (Windows, 18/12/2026)

`verify_schedule.py`: đạt 11 nhóm kiểm thử, gồm các điều kiện an toàn, quyền truy cập, lưu lịch, xử lý ACK và khôi phục sau restart. `verify_edge_mqtt.py`: đạt thử nghiệm Mosquitto thật trên loopback với ESP32 giả lập; một START tới node sau 432 ms, 18 bản tin được lưu, hoàn tất lượt tưới 3 giây và không gửi lặp START khi khởi động lại Hub. Chưa kiểm thử trên Pi hoặc nhà kính thật. Chi tiết và lệnh chạy lại tại [extension/EDGE_SCHEDULING.md](extension/EDGE_SCHEDULING.md).
