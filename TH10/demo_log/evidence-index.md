# Chỉ mục minh chứng TH10

## Dữ liệu runtime đã có trong repo

Ba log dưới đây được sao chép từ `TH10/logs/`, giữ tên và timestamp nguồn của một phiên ngày 01/12/2026:

- [ingest_20261201_113452.jsonl](ingest_20261201_113452.jsonl) — 216 bản ghi node01, theo summary trong log nguồn.
- [access_20261201_113452.jsonl](access_20261201_113452.jsonl) — audit API; các dòng được ghi ở loopback.
- [decisions_20261201_113452.jsonl](decisions_20261201_113452.jsonl) — lệnh, ACK và quyết định tự động.
- [telemetry-20261201.csv](telemetry-20261201.csv) — 55 mẫu node01 trích xuất chỉ-đọc từ `TH10/data/greenhouse.db`, trong khoảng `2026-12-01T14:17:52.712+07:00` đến trước `2026-12-01T14:22:52.713+07:00`.
- [telemetry-20261201.png](telemetry-20261201.png) — biểu đồ nhiệt độ/độ ẩm được tạo từ chính 55 mẫu CSV; đây là biểu đồ dữ liệu, không phải ảnh chụp mô hình hay dashboard.

Đây là dữ liệu cũ đã có trong repo, không phải buổi chạy mới do lượt làm việc này thực hiện. Log/CSV không chứng minh hệ thống đã chạy trên Raspberry Pi.

## Kiểm thử phần mềm thực hiện ngày 19/12/2026

- [software-e2e.json](software-e2e.json) — `verify_e2e.py` đạt; dùng MQTT stub cho kiểm thử end-to-end phần mềm.
- [schedule-simulation.json](schedule-simulation.json) — `verify_schedule.py` đạt; dùng DB tạm, đồng hồ giả lập và MQTT stub.
- [mqtt-loopback-simulation.json](mqtt-loopback-simulation.json) — `verify_edge_mqtt.py` đạt với Mosquitto thật trên loopback và node giả lập; kiểm thử này không dùng TLS.

Các kết quả trên là kiểm thử phần mềm, không phải kiểm chứng trên phần cứng thật. Hiện chưa có log/CSV/ảnh của một buổi chạy Raspberry Pi; Pi chưa được mượn. Cần bổ sung ảnh chụp dashboard hoặc mô hình từ buổi chạy thật khi có thiết bị.

## Phần còn chờ

- Chạy lại nghiệm thu trên mô hình và lưu ảnh/screenshot có thể đối chiếu với timestamp log.
- Khi mượn được Pi, lưu log, CSV và ảnh riêng, ghi rõ thiết bị, ngày giờ, cấu hình mạng và phiên bản commit.
- Nguồn PlantUML và bản xuất của năm góc nhìn hệ thống tại [../diagrams/](../diagrams/). Các hình đã dùng trong báo cáo được lưu ở [TH1/diagrams](../../TH1/diagrams/).
