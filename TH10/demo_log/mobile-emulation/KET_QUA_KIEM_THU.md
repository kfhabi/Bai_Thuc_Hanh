# Minh chứng kiểm thử giao diện Mobile PWA của TH10

- Thời điểm kiểm thử: khoảng 17:33–17:35 (UTC+7), ngày 21/12/2026.
- Môi trường: trình duyệt trên laptop, thiết lập khung nhìn điện thoại 390 × 844 CSS pixel.
- Địa chỉ kiểm thử: `http://localhost:8060/mobile.html`.
- Máy chủ: TH10 Sandbox với dữ liệu hai node và ACK mô phỏng. Các lệnh không điều khiển phần cứng thật.

| Minh chứng | Kết quả quan sát |
| --- | --- |
| [01 - Đăng nhập](01-dang-nhap.jpg) | Hiển thị biểu mẫu tên đăng nhập và mật khẩu ở kích thước màn hình điện thoại. |
| [02 - Giám sát](02-giam-sat-operator.jpg) | Operator đăng nhập thành công; có nhiệt độ, độ ẩm, cảm biến mưa, trạng thái bơm và biểu đồ. Menu Quản trị không xuất hiện. |
| [03 - Lệnh START](03-start-xac-nhan-ack.jpg) | `cmd_id` `62bd04e1-2391-4131-a5f1-a4c09445961d` được xác nhận, ACK mô phỏng sau 121 ms. |
| [04 - Lệnh STOP](04-stop-xac-nhan-ack.jpg) | `cmd_id` `142b831a-ad5d-4a4c-a520-22c292f1c48b` được xác nhận, ACK mô phỏng sau 121 ms. |
| [05 - Nhật ký lệnh](05-nhat-ky-lenh.jpg) | Nhật ký đồng bộ hiển thị START và STOP đều đã xác nhận. |
| [06 - Lịch tưới của Operator](06-operator-chi-xem-lich-tuoi.jpg) | Người vận hành chỉ có quyền xem lịch tưới. |
| [07 - Quản trị](07-quan-tri-admin.jpg) | Admin có tab Quản trị, điều chỉnh chế độ, ngưỡng, sao lưu và truy cập quản lý tài khoản. |
| [08 - Thêm lịch tưới](08-admin-them-lich-tuoi.jpg) | Admin thêm lịch 06:30 trong 15 giây, hệ thống hiển thị lịch đã lưu. Lịch thử được xóa sau kiểm thử. |
| [09 - Tài khoản](09-quan-ly-tai-khoan.jpg) | Liên kết từ Mobile PWA mở Dashboard quản lý tài khoản ở khung nhìn hẹp. |

Kết thúc kiểm thử, lệnh STOP đã được xác nhận, lịch tưới thử nghiệm đã được xóa và phiên đăng nhập kiểm thử đã đăng xuất.

## Phạm vi minh chứng

Ảnh được chụp trực tiếp từ giao diện chạy thật trong trình duyệt giả lập kích thước điện thoại. Kiểm thử xác nhận luồng đăng nhập, hiển thị dữ liệu mô phỏng, thao tác UI và vòng lệnh/ACK mô phỏng. Cần kiểm thử riêng trên thiết bị điện thoại thật nếu muốn nghiệm thu truy cập qua 4G/5G, khả năng cài đặt PWA và kết nối phần cứng thực tế. Việc thực thi tự động lịch tưới khi đến giờ cũng chưa được xác nhận trong ca kiểm thử này.
