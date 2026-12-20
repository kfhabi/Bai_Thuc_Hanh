# Điều khiển tự động và lập lịch tưới tại biên

## Vấn đề và thiết kế

TH10 ban đầu chạy bộ luật và các dịch vụ trên máy tính. Phần mở rộng cho phép chuyển bộ dịch vụ này sang Raspberry Pi ở nhà kính, đồng thời thêm lịch tưới hằng ngày, lưu cấu hình và lịch sử vào `greenhouse.db`.

**Phương án cơ sở để so sánh:** giữ TH10 trên máy tính với chế độ Thủ công và Tự động theo nhiệt độ. Phương án mở rộng chạy cùng broker, bộ thu và Hub trên Pi, thêm lịch hằng ngày với dữ liệu lưu bền qua restart. Hai phương án sử dụng cùng firmware ESP32, giao thức MQTT/ACK và cơ chế an toàn để có thể đối chiếu. Lịch tưới giúp thực hiện tại giờ đã định trong khi laptop tắt, miễn Pi và mạng nội bộ vẫn hoạt động.

```mermaid
flowchart LR
    ESP[ESP32 giữ nguyên firmware] <-->|MQTT TLS| PI[Raspberry Pi: Mosquitto và Hub]
    PI --> DB[(SQLite: số đo, lịch, lượt tưới)]
    WEB[Trình duyệt máy tính/điện thoại] <-->|HTTPS| PI
```

Ba chế độ loại trừ nhau gồm Thủ công, Tự động theo nhiệt độ và Theo lịch. Admin quản lý lịch; Operator và Admin có quyền xem lịch và gửi lệnh STOP. Chọn tối đa 24 lịch hằng ngày theo giờ Việt Nam (UTC+7), thời gian chạy 3–300 giây. Tắt/xóa một lịch ảnh hưởng lượt tiếp theo; dùng STOP để dừng lượt đang thực hiện.

Máy chủ ghi nhận lượt đến hạn vào SQLite trước khi gửi START. Một lượt được nhận dạng bởi `(schedule_id, scheduled_at)` và chỉ được gửi một lần. Máy chủ kiểm tra dữ liệu nhiệt độ, độ ẩm, trạng thái mưa, tuổi dữ liệu tối đa 7 giây, trạng thái STOPPED và khoảng nghỉ của bơm. Lệnh START mang giới hạn chạy của riêng lượt; bộ điều khiển ESP32 giữ giới hạn thời gian và FSM hiện có. Lịch quá giờ hơn 15 giây bị bỏ qua; lượt đang dang dở khi Hub khởi động lại được đánh dấu gián đoạn. Chế độ Theo lịch và các lịch còn hiệu lực được phục hồi từ SQLite. Phản hồi START và phản hồi STOP hoặc trạng thái dừng từ telemetry được dùng để xác nhận kết quả ở mức điều khiển.

## Kiểm thử trên máy tính

Chạy từ gốc `Code_thuc_hanh` bằng môi trường Python có `paho-mqtt`:

```powershell
& TH5/.venv/Scripts/python.exe -B TH10/scripts/verify_e2e.py
& TH5/.venv/Scripts/python.exe -B TH10/scripts/verify_schedule.py
& TH5/.venv/Scripts/python.exe -B TH10/scripts/verify_edge_mqtt.py
```

Kịch bản kiểm tra API, phân quyền, lập lịch, điều kiện chặn tưới, ACK, lệnh dừng, lịch quá hạn, khôi phục và sao lưu SQLite. Kịch bản thứ ba cần Mosquitto cài trên máy tính; đặt `MOSQUITTO_EXE` nếu đường dẫn khác mặc định. Nó chạy broker, bộ thu và Hub thật trên các cổng loopback riêng, còn ESP32 là một chương trình giả lập. MQTT/HTTP không mã hóa chỉ dùng trong phép thử cô lập này.

### Kết quả thử ngày 18/12/2026 (Windows)

| Phép thử | Kết quả |
|---|---|
| Kiểm thử tích hợp TH10 có sẵn | 7 nhóm đạt |
| Kiểm thử lịch tưới với MQTT stub, DB tạm và đồng hồ giả lập | 11 nhóm đạt |
| Mosquitto thật + TH5 ingest + Hub + ESP32 giả lập | Đạt |
| Độ trễ một lượt tưới từ giờ dự kiến đến khi node giả lập nhận START | 432 ms |
| Số bản ghi telemetry lưu trong lần thử Mosquitto | 18 |
| Thời lượng đặt cho lượt tưới | 3 giây, lịch sử hoàn tất |
| Khởi động lại Hub và mở lại DB | Chế độ Theo lịch và nhật ký được phục hồi |
| Số START phát sinh lại sau khi restart trong cửa sổ 15 giây | 0 |

Đây là kết quả kiểm thử phần mềm cục bộ, chưa có phép đo trên Raspberry Pi hoặc mô hình nhà kính thật. Độ trễ 432 ms thuộc một lần thử loopback, không phải độ trễ trung bình trên hệ thực tế.

## Kiểm thử khi mượn Pi

Làm theo [SETUP_PI.md](../SETUP_PI.md). Trên dashboard tạo lịch lần tới, đặt thời gian chạy ngắn phù hợp với mô hình, bật chế độ Theo lịch và đối chiếu thời gian dự kiến, bắt đầu, kết thúc. Lặp lại khi tắt laptop, sau khi restart Hub/Pi và khi tín hiệu mưa hoặc dữ liệu bị lỗi. Lưu bản sao SQLite, log quyết định, video và kết quả từng ca. Chỉ đánh giá việc bơm nước thực tế bằng quan sát trực tiếp; ACK và telemetry xác nhận hành vi điều khiển trên ESP32.

Phạm vi mới là điều khiển và lưu dữ liệu tại Pi, lịch tưới hằng ngày và phục hồi lịch sau gián đoạn. Khi Pi hoặc mạng MQTT ngừng hoạt động, lịch không thể gửi lệnh mới; FSM ESP32 vẫn giữ giới hạn chạy. Việc khởi động đúng lịch cần đồng hồ đã đồng bộ, nguồn và Wi-Fi độc lập với laptop. Không thay đổi firmware.

Trong phép so sánh tiếp theo, sử dụng cùng nhà kính, thời lượng và điều kiện mạng. Ghi thời điểm đến hạn, thời điểm gửi START/ACK, số lượt tưới thành công hoặc bị bỏ qua, lý do bỏ qua, và kết quả phục hồi khi khởi động lại. Kết quả Pi thực tế sẽ bổ sung sau buổi kiểm chứng; về lâu dài có thể bổ sung đo lưu lượng để xác nhận lượng nước và đánh giá chiến lược tưới trên nhiều ngày.
