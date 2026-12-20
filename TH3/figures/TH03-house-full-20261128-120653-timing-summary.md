# TH03 - Kết quả phân tích thời gian xử lý

Nguồn: [TH03-house-full-20261128-120653-events.csv](../data/greenhouse/TH03-house-full-20261128-120653-events.csv). Các số dưới đây được tính từ log thực tế đã thu.

Tệp có 1 mốc khởi động. Phân tích phiên cuối. Dùng dữ liệu từ mốc LOAD đầu tiên 42638 ms đến 73576 ms và tách 2 đoạn LOAD. Loại dòng timer và millis đầu mỗi đoạn vì khoảng đo có thể bắt đầu trước khi đổi điều kiện. Thống kê timer chỉ dùng dòng pending=1 và báo riêng các dòng có tick dồn.

**Các khoảng đo là thời điểm loop xử lý sự kiện, không phải thời điểm ISR hay phép đo dạng sóng timer.**

| Điều kiện | Loại | Số khoảng giữ lại | Min (ms) | Trung bình (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|
| LOAD OFF | timer | 151 | 99.996 | 100.000000 | 100.004 |
| LOAD OFF | millis | 151 | 100.000 | 100.000013 | 100.002 |
| LOAD ON | timer | 151 | 97.117 | 100.002642 | 101.561 |
| LOAD ON | millis | 150 | 100.258 | 100.346133 | 101.518 |

Trong vùng phân tích: pending lớn nhất = 1; số dòng pending > 1 = 0.
Số sự kiện button trong phần log được phân tích: 0. Với log hiện tại, mô tả LOAD ON là tác vụ phụ có giới hạn 3000 microsecond mỗi vòng; không nhận là đã có thao tác nút nếu không có sự kiện tương ứng.

## Các đoạn đã dùng

| Đoạn | LOAD | Từ (ms) | Đến (ms) | Timer giữ | Millis giữ |
|---:|---|---:|---:|---:|---:|
| 1 | OFF | 42638 | 57840 | 151 | 151 |
| 2 | ON | 57840 | 73576 | 151 | 150 |

## Diễn giải

Log cấu hình timer ghi tần số APB 80000000 Hz, hệ số chia 80, ngưỡng 100000 tick và chu kỳ đặt 100000 µs. ISR tăng bộ đếm, loop nhận bộ đếm và ghi thời gian xử lý.

Khi LOAD ON, tác vụ phụ làm thời điểm xử lý ở loop thay đổi. Không diễn giải khoảng xử lý ngắn hơn 100 ms thành chu kỳ ngắt phần cứng bị đổi. Khi một tick được xử lý trễ, khoảng đến lần xử lý tick sau có thể ngắn lại.

Không dùng riêng các kết quả này để khẳng định đáp ứng thời gian thực trong mọi tình huống. Khi so sánh với TH2, ghi đúng chu kỳ đặt và tác vụ của từng lượt.
