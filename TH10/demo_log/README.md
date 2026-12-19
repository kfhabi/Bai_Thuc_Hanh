# Minh chứng kiểm chứng TH10 (`demo_log/`)

Thư mục này lưu log runtime, dữ liệu đo đã lưu và kết quả kiểm thử phần mềm TH10. Nguồn gốc và giới hạn của từng tệp được ghi trong [evidence-index.md](evidence-index.md); không mặc định mọi minh chứng đều là kết quả chạy trên phần cứng. Không đưa khóa riêng tư, mật khẩu hay Bearer token thật vào đây.

## Bằng chứng hiện có

Danh sách, nguồn gốc và giới hạn của các tệp hiện được lưu trong [evidence-index.md](evidence-index.md). Các log ngày 01/12/2026 và CSV được trích từ cơ sở dữ liệu TH10 đã có trong repo; chúng không phải lượt chạy Pi mới. Kết quả kiểm thử phần mềm ngày 19/12/2026 được ghi riêng và không thay thế kiểm thử phần cứng.

Đối với phiên nghiệm thu trực tiếp tiếp theo, sau khi kết thúc kịch bản tại [../HUONG_DAN_DEMO_NGHIEM_THU.md](../HUONG_DAN_DEMO_NGHIEM_THU.md), chạy lệnh chép log ở cuối hướng dẫn để lưu lại:

- `ingest_demo.jsonl` — nhật ký thu nhận đa node từ `TH5/ingest_service.py` (`sv23110186/+/telemetry` qua TLS `8883`).
- `access_demo.jsonl` — nhật ký kiểm toán RBAC (`401` / `403` / `200` / `202`) từ `TH10/services/hub_server.py`.
- `decisions_demo.jsonl` — nhật ký vòng lệnh–ACK (`cmd_id`), timeout `5s`, quyết định luật tự động `TH7` và biên bản sao lưu trực tuyến SQLite `TH9` (`db_backup_verified`).
