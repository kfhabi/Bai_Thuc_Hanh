# Đối chiếu cùng luồng điều khiển trên Web PC và Mobile PWA

Kiểm thử ngày 21/12/2026 trên TH10 Sandbox chạy cục bộ ở Windows. Mobile PWA được kiểm thử bằng trình duyệt giả lập màn hình 390 × 844 CSS pixel vào khoảng 17:33. Web PC được kiểm thử trong trình duyệt khung nhìn máy tính vào khoảng 17:40. Cả hai đăng nhập tài khoản Operator, chọn `node01`, gửi START rồi STOP ở chế độ thủ công. Hub nhận phản hồi ACK từ ESP32 giả lập.

| Môi trường | Lệnh | Thời gian Hub gửi–nhận ACK (ms) | Trạng thái phản hồi |
| --- | --- | ---: | --- |
| Mobile PWA (giả lập kích thước điện thoại) | START | 121 | confirmed / RUNNING |
| Mobile PWA (giả lập kích thước điện thoại) | STOP | 121 | confirmed / STOPPED |
| Web PC | START | 124 | confirmed / RUNNING |
| Web PC | STOP | 122 | confirmed / STOPPED |

Thời gian được tính bằng hiệu giữa `ack.received_at_ms` và `issued_at_ms` trong dữ liệu trả về từ API `/api/commands/{cmd_id}`. Có hai lệnh trên mỗi giao diện. Các số đo phản ánh ca thử Sandbox sử dụng ACK mô phỏng, chưa đủ để kết luận về độ trễ thực địa hoặc ưu thế hiệu năng giữa các giao diện.

- [Bản ghi bốn lệnh từ API](start-stop-comparison.json)
- [Web PC - Bật bơm, trạng thái RUNNING](01-web-pc-start-confirmed.jpg)
- [Web PC - Tắt bơm, trạng thái STOPPED](02-web-pc-stop-confirmed.jpg)
- [Web PC - Nhật ký và cmd_id](03-web-pc-nhat-ky.jpg)
- [Mobile PWA - Bật bơm](../mobile-emulation/03-start-xac-nhan-ack.jpg)
- [Mobile PWA - Tắt bơm](../mobile-emulation/04-stop-xac-nhan-ack.jpg)
- [Mobile PWA - Nhật ký](../mobile-emulation/05-nhat-ky-lenh.jpg)

Kết quả cho thấy cả hai giao diện cùng thực hiện được luồng điều khiển và xác nhận ACK trên Hub. Ca thử được kết thúc với trạng thái bơm mô phỏng STOPPED. Điện thoại vật lý, kết nối qua 4G/5G và việc thực thi lệnh trên mô hình nhà kính thật cần được nghiệm thu riêng.
