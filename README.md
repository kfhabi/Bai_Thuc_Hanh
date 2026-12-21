# Bài thực hành Phát triển ứng dụng IoT (CSE3069)

- **Sinh viên:** Đào Phương Linh
- **Mã sinh viên:** `23110186`

Danh sách các bài thực hành hiện có:

| Bài thực hành | Nội dung chính | Tài liệu |
| --- | --- | --- |
| [TH1](TH1/) | Đọc sơ đồ mạch nhà kính, truy vết chân và chức năng hệ thống | [Phiếu cá nhân TH1](TH1/README.md) |
| [TH2](TH2/) | Đọc cảm biến trên mô hình nhà kính, xử lý ADC và LCD, lọc MA5, so sánh `millis()` với `delay()` | [README TH2](TH2/README.md) |
| [TH3](TH3/) | Điều khiển thiết bị an toàn bằng FSM, PWM, ngắt ngoài và Timer phần cứng | [README TH3](TH3/README.md) |
| [TH4](TH4/) | Truyền dữ liệu MQTT với các tác vụ FreeRTOS và hàng đợi giới hạn | [README TH4](TH4/README.md) |
| [TH5](TH5/) | Thu nhận và kiểm tra dữ liệu MQTT, lưu SQLite WAL, truy vấn và kiểm thử tải đồng thời | [README TH5](TH5/README.md) |
| [TH6](TH6/) | Giao diện giám sát, API điều khiển và vòng lệnh bất đồng bộ `cmd_id` ↔ ACK | [README TH6](TH6/README.md) |
| [TH7](TH7/) | Tự động hóa theo luật Hysteresis, phối hợp lệnh tự động và thủ công | [README TH7](TH7/README.md) |
| [TH8](TH8/) | Phân quyền RBAC, MQTT ACL, TLS và nhật ký kiểm toán | [README TH8](TH8/README.md) |
| [TH9](TH9/) | Đệm và gửi bù khi mất mạng, LWT, Deep Sleep, sao lưu và khôi phục SQLite | [README TH9](TH9/README.md) |
| [TH10](TH10/) | Tích hợp hệ thống Nhà kính IoT end-to-end, Dashboard web và kiểm thử tích hợp | [README TH10](TH10/README.md) |

## Hồ sơ cuối kỳ

- [Mã nguồn dùng chung](common/) và [firmware Arduino Uno đọc cảm biến](uno_dht/README.md).
- [Năm sơ đồ hệ thống](TH10/diagrams/README.md) (tệp nguồn và bản xuất).
- [Hướng dẫn chạy hệ tích hợp](TH10/RUN.md), [triển khai Raspberry Pi](TH10/SETUP_PI.md) và [kịch bản nghiệm thu](TH10/HUONG_DAN_DEMO_NGHIEM_THU.md).
- [Dữ liệu, log và kiểm thử](TH10/eval/README.md), [tổng hợp kết quả](TH10/test_summary.md).
- [Phần mở rộng điều khiển và lập lịch tưới tại biên](TH10/extension/EDGE_SCHEDULING.md), [đóng góp cá nhân và nguồn hỗ trợ](TH10/README.md#53-phần-tự-thực-hiện-và-nguồn-kế-thừa).

Báo cáo PDF, slides PDF/tệp chỉnh sửa và minh chứng phiên nghiệm thu Raspberry Pi trên nhà kính sẽ được bổ sung khi hoàn thành. Mã commit hoặc tag nộp chính thức ghi theo phiên bản đã dùng để nghiệm thu.
