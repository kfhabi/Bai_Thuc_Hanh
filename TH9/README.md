# Bài 9 — Xử lý mất mạng và khôi phục

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

## File trong repo này

- [firmware/src/buffer_node.cpp](firmware/src/buffer_node.cpp) — firmware node đo `node02` trên mô hình nhà kính (đọc DHT11 qua Uno I²C `0x08`), bộ đệm vòng RAM `64` mẫu, khai báo Last Will (`LWT`) và gửi bù giữ nguyên `(device_id, boot_id, seq)` sau `120 giây` mất Wi-Fi.
- [firmware/src/deep_sleep_node.cpp](firmware/src/deep_sleep_node.cpp) — firmware node chuyên đo ngủ sâu (`thức → đọc Uno 0x08 DHT11 → gửi MQTT TLS → giữ chân an toàn bơm → ngủ 20s`), đối chứng bộ nhớ `RTC_DATA_ATTR` với RAM thường.
- [measure_outage.py](measure_outage.py) — công cụ đối chiếu log Serial `COM3` với JSONL của `TH5/ingest_service.py` để đếm chính xác mẫu phát sinh, nhận duy nhất, mất và trùng.
- [loss_table.md](loss_table.md) & [log_disconnect.txt](log_disconnect.txt) — bảng tổng hợp và log gốc ca ngắt Wi-Fi 2 phút (`120,004 s`) trên mô hình nhà kính thật (kèm [ingest_outage_log.txt](ingest_outage_log.txt) và [status_lwt_log.txt](status_lwt_log.txt)).
- [log_deepsleep.txt](log_deepsleep.txt) — nhật ký 3 chu kỳ thức–đo–gửi–ngủ liên tiếp trên ESP32 nhà kính và bản ghi nhận được qua MQTT TLS `8883`.
- [backup_restore.py](backup_restore.py), [restore_log.txt](restore_log.txt) & [backup/manifest.json](backup/manifest.json) — công cụ và biên bản sao lưu trực tuyến SQLite WAL (`sqlite3.Connection.backup()`), khôi phục sang tệp DB độc lập, kiểm tra `PRAGMA integrity_check` và đối chiếu `SHA-256` trên cửa sổ thời gian tuyệt đối cố định.

## 6.1 Đệm và giới hạn

- **Nơi đệm, sức chứa và chính sách khi đầy:** Bộ đệm đặt trong **RAM của ESP32** (`Sample ring[64]` trong [firmware/src/buffer_node.cpp](firmware/src/buffer_node.cpp)), sức chứa **64 mẫu** (tương ứng $64 \times 3\,\text{s} = 192\,\text{giây} > 120\,\text{giây}$ ngắt mạng của bài thí nghiệm). Chọn RAM thay vì ghi trực tiếp từng mẫu 3 giây/lần xuống Flash để tránh hao mòn chu kỳ xóa/ghi Flash và không gây trễ vòng lấy mẫu. Khi đầy (`used == 64`), firmware áp dụng chính sách **bỏ mẫu mới (`buffered: false`)**, giữ nguyên hàng đợi FIFO từ đầu sự cố để bảo toàn diễn biến lúc bắt đầu đứt mạng.
- **Kết quả thực nghiệm ngắt Wi-Fi 2 phút & LWT ([loss_table.md](loss_table.md), [log_disconnect.txt](log_disconnect.txt)):**
  - Gửi lệnh `'o'` qua `COM3` lúc `14:34:27.770+07:00` (`boot_id=6f3569a3caf867ec`, `uptime_ms=6340` → `126344`, tổng thời gian mất mạng **`120004 ms`**): ESP32 ngắt kết nối đột ngột không gửi gói `DISCONNECT`; sau **21,6 giây** (`14:34:49.407+07:00`, hết hạn keepalive `15s`), broker tự động phát bản tin `LWT` `{"online":false,"reason":"lwt"}` lên `sv23110186/node02/status` ([status_lwt_log.txt](status_lwt_log.txt)).
  - Trong 120 giây offline, node phát sinh **`40` mẫu** (`seq = 3 … 42`, `buffer_full_dropped = 0`). Khi bật lại Wi-Fi lúc `14:36:27.432+07:00`, ESP32 kết nối lại MQTT TLS sau **`1177 ms`**, phát `{"online":true}` và xả tuần tự toàn bộ hàng đợi. Kết quả đối chiếu bằng `measure_outage.py`: **`generated = 40`, `received_unique = 40`, `lost = 0`, `duplicate = 0`**.
- **Vì sao bộ đệm hữu hạn không thể bảo đảm "không mất dữ liệu" nếu mất mạng kéo dài vô thời hạn?** Dung lượng RAM trên ESP32 là hữu hạn (`64` mẫu $\approx 192\,\text{giây}$), trong khi cảm biến sinh dữ liệu liên tục theo thời gian (`20 mẫu/phút`). Nếu đứt mạng vượt quá `192 giây`, bộ đệm chắc chắn đầy và bắt buộc phải bỏ bớt mẫu; ngoài ra bộ đệm trên RAM cũng mất trắng nếu thiết bị sụt nguồn cứng trước khi mạng khôi phục.
- **Kết quả sao lưu & khôi phục SQLite WAL ([restore_log.txt](restore_log.txt)):** Dùng `sqlite3.Connection.backup()` chụp nhất quán `TH5/data/telemetry.db` sang `backup/telemetry_backup.db` rồi khôi phục sang `backup/telemetry_restored.db` (tệp DB gốc giữ nguyên). Kiểm tra trên cửa sổ thời gian cố định `2026-11-28T14:29:09.738+07:00` → `2026-11-28T14:42:11.713+07:00` cho `node02`: `PRAGMA integrity_check = ok`, khớp chính xác **`63 / 63` bản ghi**, mã băm dữ liệu `row_sha256 = 341913707a29ffef893426e8901017956025009fb19e1b7413abe79c5150b98d` (`matched = true`).

## 6.2 Thí nghiệm deep sleep

- **Ba chu kỳ thức–đo–gửi–ngủ liên tiếp trên ESP32 nhà kính ([log_deepsleep.txt](log_deepsleep.txt), `boot_id=280a4e09d38673ac`):**
  1. **Chu kỳ 1 (`14:41:05` → `14:41:18`):** `wake_reason="boot"`, `rtc_cycle=1`, `rtc_seq=1`, `ram_seq=0` → kết nối Wi-Fi + NTP + TLS (`reconnect_ms=12682`), đọc DHT11 thật qua Uno `0x08` (`27.0°C`, `46.0%`), gửi thành công `seq=1` + trạng thái `{"online":false,"reason":"sleep"}`, ngủ sâu `20s`.
  2. **Chu kỳ 2 (`14:41:37` → `14:41:40`, `rst:0x5 DEEPSLEEP_RESET`):** `wake_reason="timer"`, `rtc_cycle=2`, `rtc_seq=2`, `ram_seq=0` → kết nối lại sau `reconnect_ms=2665`, gửi `seq=2` (`27.0°C`, `46.0%`), ngủ sâu `20s` (`awake_ms=2776`).
  3. **Chu kỳ 3 (`14:42:00` → `14:42:10`, `rst:0x5 DEEPSLEEP_RESET`):** `wake_reason="timer"`, `rtc_cycle=3`, `rtc_seq=3`, `ram_seq=0` → kết nối lại sau `reconnect_ms=10075`, gửi `seq=3` (`27.0°C`, `46.0%`), ngủ sâu `20s`.
- **Dữ liệu còn và mất qua giấc ngủ sâu:** Các biến gắn `RTC_DATA_ATTR` (`rtcCycle`, `rtcSeq`, `rtcBootId`) nằm trong **RTC Slow Memory** nên **còn nguyên** và tăng liên tục `1 → 2 → 3`; ngược lại biến RAM thường (`ramSeq`, dù được `++ramSeq` ở mỗi lần thức) bị xóa sạch khi tắt nguồn SRAM nên **luôn quay về `0`** ở đầu mỗi chu kỳ; dữ liệu đã commit vào SQLite WAL trên PC tất nhiên còn bền vững. *Giới hạn kết luận:* Do chưa mắc ampe kế phần cứng nối tiếp đường nguồn, bài thí nghiệm chỉ kết luận **chức năng sleep/wake, giữ chân GPIO an toàn (`gpio_deep_sleep_hold_en`) và lưu trạng thái RTC hoạt động đúng**, chưa kết luận định lượng mức tiết kiệm điện năng.
- **Phân vai node — Node nào được ngủ, node nào phải luôn hoạt động?**
  - **Node điều khiển `node01` bắt buộc luôn thức:** vì giữ máy trạng thái an toàn Bài 3 (`SafetyTask` chu kỳ `20 ms`), phải ngắt tải đúng hạn `5000 ms`, giám sát liên tục tuổi mẫu cảm biến để khóa `FAULT` và nhận lệnh `STOP` khẩn cấp tức thời qua MQTT.
  - **Chỉ node chuyên đo `node02`** (không điều khiển tải công suất, chỉ thu thập vi khí hậu định kỳ) mới được phép vào chế độ Deep Sleep.

## 6.3 Đóng góp cá nhân

Bài thực hành cá nhân do em (**Đào Phương Linh — 23110186**) trực tiếp thực hiện và kiểm chứng trên phần cứng mô hình nhà kính:
- Phát triển và hiệu chỉnh [firmware/src/buffer_node.cpp](firmware/src/buffer_node.cpp) cùng [firmware/src/deep_sleep_node.cpp](firmware/src/deep_sleep_node.cpp) tương thích bus cảm biến Uno I²C `0x08` của mô hình nhà kính và khóa mức logic `GPIO17=HIGH` bằng `gpio_hold_en` để máy bơm 12V không kích nhầm trong lúc ESP32 ngủ sâu.
- Thực hiện phép thử ngắt Wi-Fi 120 giây có ghi LWT, phát hiện và xử lý lỗi nghẽn `stdout=PIPE` ở script thu log thử nghiệm rồi đo lại sạch từ đầu đạt `40/40` mẫu (`lost=0`, `duplicate=0`), lập [loss_table.md](loss_table.md) và [log_disconnect.txt](log_disconnect.txt).
- Chạy và thu log 3 chu kỳ Deep Sleep liên tiếp ([log_deepsleep.txt](log_deepsleep.txt)) và thực hiện quy trình sao lưu trực tuyến → khôi phục → kiểm chứng toàn vẹn `SHA-256` trên SQLite WAL ([backup_restore.py](backup_restore.py), [restore_log.txt](restore_log.txt)).
