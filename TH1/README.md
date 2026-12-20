# Bài 1 — Đọc mạch và vẽ hệ thống theo mẫu

- Họ tên: Đào Phương Linh
- MSSV: 23110186

Bài thực hành này tập trung đọc sơ đồ mạch Farm House Rev 1.0.1, truy vết các GPIO, đường giao tiếp cảm biến và mạch công suất. Hồ sơ cá nhân đã có gồm:

- [Phiếu cá nhân đã xuất PDF](phieu-ca-nhan.pdf).

Năm góc nhìn của hệ thống được lưu tại đây từ báo cáo cá nhân `Báo cáo PTUD - Copy.docx` (Chương 3, phiên bản cập nhật theo hệ thống tích hợp cuối kỳ):

| Góc nhìn | Bản xuất trong báo cáo |
| --- | --- |
| Chức năng | [Hình 3.1](diagrams/01-use-case.png) |
| Triển khai | [Hình 3.2](diagrams/02-deployment.png) |
| Trình tự dữ liệu | [Hình 3.3](diagrams/03-data-sequence.png) |
| Trình tự lệnh | [Hình 3.4a](diagrams/04a-command-sequence.png), [Hình 3.4b](diagrams/04b-command-sequence.png) |
| Máy trạng thái an toàn | [Hình 3.5](diagrams/05-fsm-safety.png) |

Nguồn PlantUML và bản xuất của bộ sơ đồ phiên bản hệ thống hiện tại được lưu ở [TH10/diagrams](../TH10/diagrams/). Bài 1 là cơ sở đọc mạch và thiết kế; mã nguồn bắt đầu được triển khai ở các bài tiếp theo.
