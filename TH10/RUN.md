# Hướng dẫn chạy lại hệ thống TH10

## Xem nhà kính thật trên laptop Windows

1. Lần đầu, cắm **ESP32 node01** bằng cáp USB dữ liệu, đóng Serial Monitor và nhấp đúp [Nap-ESP32-lan-dau.cmd](Nap-ESP32-lan-dau.cmd). Chọn cổng USB của ESP32 trong danh sách. Firmware của laptop này đã cấu hình Wi-Fi **VJU Office**. Các lần sau chỉ cần cấp nguồn cho mô hình.
2. Kết nối laptop vào **VJU Office** rồi nhấp đúp [Mo-web-nha-kinh.cmd](Mo-web-nha-kinh.cmd). Cửa sổ khởi động Docker, bộ thu MQTT, Hub và tunnel **ngrok** rồi tự mở link cố định `https://sinuous-upstream-tray.ngrok-free.dev/` (tự dự phòng về `http://127.0.0.1:8061/` nếu không có mạng hoặc ngrok chưa sẵn sàng). Giữ cửa sổ này mở trong lúc demo. Dùng tài khoản web của hệ thống thật.
3. Chọn **Tổng quan → node01**. Khi có mẫu mới, web hiện **Nguồn của Hub: MQTT nhà kính**. Theo dõi số `seq` tăng và thời điểm nhận cập nhật. Khi ESP32 ngừng gửi hơn 30 giây, Dashboard đánh dấu mẫu cũ. Các số liệu cũ vẫn có thể xem ở phần lịch sử.

Firmware phát còi một lần nếu **2 lệnh bật bơm đủ điều kiện liên tiếp** đều không đưa trạng thái ESP32 sang `RUNNING`; các chặn an toàn như đang nghỉ hoặc lỗi cảm biến không bị tính nhầm. Cảnh báo dựa trên trạng thái điều khiển, không chứng minh nước đang chảy; muốn phát hiện bơm kẹt cần cảm biến lưu lượng/dòng điện. Nhiệt độ và độ ẩm không dùng làm tiêu chí vì có thể không đổi sau khi tưới.

Laptop thông báo địa chỉ broker trên Wi-Fi bằng mDNS. Firmware mới tìm lại địa chỉ này khi kết nối MQTT và xác thực broker bằng CA đã nạp. Mạng cần cho ESP32 và laptop liên lạc qua mDNS (UDP 5353) và MQTT (TCP 8883), đồng thời cho ESP32 đồng bộ giờ NTP. Nếu trường chặn liên lạc giữa các thiết bị, cần mạng được phép kết nối ngang hoặc hỗ trợ từ quản trị mạng. Khi laptop đổi mạng hoặc đổi IP trong lúc chạy, đóng cửa sổ hệ thống và mở lại.

Trên máy Windows mới, cần cài các thư viện trong [requirements.txt](requirements.txt) và chuẩn bị broker cùng tài khoản theo [SETUP.md](SETUP.md). Lần đầu mở, các thông tin dịch vụ được lưu bằng cơ chế bảo vệ thông tin đăng nhập của Windows cho người dùng hiện tại trong `TH10/data/field-services.clixml`.

### Xem từ điện thoại qua 4G/5G

Mở web nhà kính bằng [Mo-web-nha-kinh.cmd](Mo-web-nha-kinh.cmd) trên laptop, hệ thống sẽ tự bật link cố định **ngrok** lưu trong `TH10/data/ngrok-domain.txt` (mặc định `https://sinuous-upstream-tray.ngrok-free.dev/`). Có thể nhấp đúp [Mo-link-dien-thoai.cmd](Mo-link-dien-thoai.cmd) để xem lại hoặc bật thủ công link này. Mở đường dẫn trên điện thoại (lần đầu trên ngrok Free bấm **Visit Site**) và đăng nhập bằng tài khoản web nhà kính; giao diện sẽ tự chọn theo kích thước màn hình. Tunnel dùng cùng Hub, dữ liệu và phân quyền với Dashboard. Laptop cần tiếp tục chạy web và có Internet.

Trong tab **Quản trị**, Admin có thể xem, thêm, sửa, khóa/mở khóa và xóa tài khoản người vận hành ngay trên điện thoại.

Các thao tác làm thay đổi dữ liệu hoặc trạng thái trên cả giao diện điện thoại và Dashboard PC đều hiện thông báo thành công/thất bại trong 3 giây. Lệnh điều khiển báo đang chờ thiết bị xác nhận trước, sau đó thông báo kết quả ACK.

Để tắt link từ thư mục TH10, chạy `.\Mo-link-dien-thoai.cmd -Stop`. Khi đóng cửa sổ `Mo-web-nha-kinh.cmd`, tunnel ngrok do cửa sổ đó bật cũng được tự động tắt. Nếu muốn dùng dự phòng **Cloudflare Quick Tunnel**, chạy `.\Mo-link-dien-thoai.cmd -Cloudflare` (cần `data/cloudflared.exe`). [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

## Chạy thử Web trên Windows (không cần phần cứng)

Từ thư mục gốc `Code_thuc_hanh`, chạy:

```powershell
.\TH5\.venv\Scripts\python.exe -X utf8 .\TH10\scripts\run_sandbox_cross_platform.py --bind 127.0.0.1 --port 8060 --insecure-http
```

Mở `http://127.0.0.1:8060/` (Dashboard) hoặc `http://127.0.0.1:8060/mobile.html` (giao diện di động). Tài khoản thử nghiệm mặc định:

| Tên đăng nhập | Mật khẩu | Quyền |
| --- | --- | --- |
| `admin` | `AdminDemo2026!` | Quản trị viên |
| `operator` | `OperatorDemo2026!` | Người vận hành |

Quản trị viên có thể quản lý tài khoản vận hành, đổi mật khẩu tài khoản, khóa/mở khóa và xóa tài khoản. Dữ liệu môi trường và ACK được mô phỏng. Theo mặc định, cơ sở dữ liệu Sandbox là tạm thời. Có thể truyền `--accounts-db <đường dẫn db thử nghiệm>` để lưu các tài khoản thử nghiệm qua lần khởi động lại.

## Triển khai hệ thống thật

- Windows và cấu hình hệ thống từ đầu: [SETUP.md](SETUP.md).
- Raspberry Pi, gồm phương án ngoại tuyến và tự khởi chạy: [SETUP_PI.md](SETUP_PI.md).
- Nghiệm thu trên mô hình thật: [HUONG_DAN_DEMO_NGHIEM_THU.md](HUONG_DAN_DEMO_NGHIEM_THU.md).
- Kiểm thử phần mềm, dữ liệu đánh giá và giới hạn: [eval/](eval/README.md), [test_summary.md](test_summary.md).

Định danh mạng, mật khẩu, token, CA và khóa riêng phải được cấu hình theo môi trường thực tế. Giữ nguyên firmware khi chuyển broker sang Pi bằng cách dùng lại host và bộ chứng chỉ hiện hành.
