# Đóng góp cá nhân - TH03

- Họ tên: **Đào Phương Linh**
- MSSV: **23110186**
- Hình thức: **Bài cá nhân theo thông báo mới của giảng viên**
- Thiết bị: ESP32 trên mô hình Farm House, Uno I²C `0x08`, dải LED công suất và nút BOOT. Các lượt thử trước trên ESP32 DevKit V1 được ghi riêng.

**Tình trạng hiện tại:** sinh viên đã thực hiện các lượt nút trên kit cá nhân, nạp firmware TH3 lên ESP32 nhà kính, thử lệnh Serial và cung cấp ảnh log. Codex hỗ trợ chỉnh code, phân tích và thu các lượt bổ sung qua COM3. Xem [log nhà kính](data/greenhouse/) và [README](README.md) để biết phạm vi của từng lượt.

| Công việc | Phần bản thân trực tiếp thực hiện | Kết quả/tệp minh chứng | Trạng thái |
|---|---|---|---|
| Chuẩn bị phần cứng | Đối chiếu mạch nhà kính, cấp nguồn ngoài 12 V và kiểm tra trạng thái khi khởi động | [Cấu hình phần cứng](README.md#41-cấu-hình-phần-cứng), [log khởi động 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) | Đã thử nhà kính, chưa có ảnh đấu LED/nút trên kit riêng |
| Nạp chương trình, đọc và thử GPIO/PWM | Sinh viên nạp bản `greenhouse-fsm` và quay video LED D3. Codex gửi ba mức qua Serial, thu log và đối chiếu với video | [Video PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4) và [CSV sự kiện](data/greenhouse/TH03-house-pwm-20261116-152559-002124-events.csv) | Đã quan sát cả ba mức trên LED báo nhà kính |
| Ngắt ngoài và chống dội | Thao tác nút GPIO27 theo hai lượt thử trên kit; bấm BOOT 10 lần trên nhà kính. Codex tính chênh lệch và ghi bảng | [IN01: cạnh thô +12, nhấn hợp lệ +10](data/TH03-IN01-LOAD-OFF-status.log); [IN02: cạnh thô +16, nhấn hợp lệ +10](data/TH03-IN02-LOAD-ON-status.log); [BOOT: 13 cạnh, 10 nhấn](data/greenhouse/TH03-house-boot-usb-20261116-161618-970635-events.csv) | Có dữ liệu hai điều kiện LOAD trên kit và lượt nhấn BOOT khi nhà kính chỉ cấp USB |
| Timer phần cứng và so sánh millis() | Chạy công cụ thu Serial, thực hiện các lần đổi LOAD OFF/ON và cung cấp log trên kit; Codex phân tích phiên/đoạn, tính thống kê, đối chiếu TH2 và ghi giới hạn phép đo | [Log và phân tích TI01-TI03](figures/TH03-20261101-221302-070107-timing-summary.md); có chín đoạn LOAD sau lần khởi động cuối, không có sự kiện nút trong tệp này | Có dữ liệu timer/millis LOAD OFF và LOAD ON; timestamp tại loop |
| DỪNG/CHẠY/LỖI và ưu tiên an toàn | Sinh viên gửi lệnh Serial để thử chạy/dừng, hết thời gian và khóa lỗi. Codex hỗ trợ chạy thêm ca phát lỗi khi đang CHẠY | [Kết quả ca thử](README.md#44-kết-quả-ba-ca-thử-bắt-buộc), [log phiên đầy đủ 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) | Đã thử đường LED báo và cấu hình dải LED GPIO13 trên mô hình |
| Cấu hình Wi-Fi bằng nút | Lượt thử của phiên bản kit cũ có minh chứng mở AP, chưa kiểm chứng đủ quy trình cấu hình | [WF00](data/TH03-WF00-AP-visibility-20261101-223328-summary.json) | Không thuộc yêu cầu TH03 hiện hành |
| Đọc đường LED đỏ/MOTOR1 nhà kính | Đối chiếu GPIO, tầng transistor/MOSFET và khóa tắt bơm theo schematic | [Cấu hình phần cứng](README.md#41-cấu-hình-phần-cứng) | Đã ghi trong README, cần tự giải thích khi bảo vệ |
| Hoàn thiện bảng thử, sơ đồ và phiếu cá nhân | Tổng hợp kết quả từ log và sơ đồ, với hỗ trợ của Codex | [Bảng thử](KET_QUA_THU_NGHIEM.md), [sơ đồ FSM](figures/fsm_diagram.png) | Bảng thử và sơ đồ có minh chứng thực tế |

## Hỗ trợ đã sử dụng

- Codex hỗ trợ chuẩn bị project, mã nguồn mẫu, công cụ thu log và tài liệu hướng dẫn/mẫu bảng thử. Ghi rõ phần mã được hỗ trợ; không nhận đó là phần tự viết độc lập.
- Sinh viên trực tiếp nạp chương trình, thao tác nút, thực hiện các lượt thử và cung cấp dữ liệu thật theo các minh chứng trên. Việc đọc và giải thích hành vi chương trình là phần sinh viên cần tự bảo vệ.
- Môi trường firmware nhà kính: PlatformIO `espressif32@6.13.0`, Arduino-ESP32 2.0.17. Cấu hình build tại [platformio.ini](platformio.ini).
- Việc kiểm tra/biên dịch trên máy tính, nếu có, phải được ghi riêng với việc chạy trên kit.

## Phần đã hiểu và phần cần hỗ trợ

- Nội dung cần tự giải thích khi bảo vệ: đường tín hiệu từ GPIO tới tải, FSM, công việc trong ISR và cách phân tích chu kỳ xử lý timer. Khả năng tự trình bày chưa được đánh giá trong các log đo.
- Chưa có minh chứng thử nút BOOT đồng thời khi cảm biến Uno hợp lệ; chưa có phép đo dạng sóng PWM hoặc dòng tải; các ca cấu hình Wi-Fi bổ sung chưa thử đầy đủ.
