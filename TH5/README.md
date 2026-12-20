# Bài 5 — Lưu và phân tích dữ liệu

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

Dịch vụ thu nhận Python (`paho-mqtt`) kết nối trực tiếp tới Broker Mosquitto của Bài 4 (`sv23110186/node01/telemetry`), kiểm tra hợp lệ từng bản tin từ **mô hình nhà kính** và lưu bền vào cơ sở dữ liệu **SQLite ở chế độ WAL (`Write-Ahead Logging`)**, hỗ trợ truy vấn theo khoảng thời gian, vẽ biểu đồ bảo toàn ngữ nghĩa `NULL` và tách tải đọc/ghi đồng thời.

## File trong repo này

- [ingest_service.py](ingest_service.py) — dịch vụ subscribe MQTT (hỗ trợ cả đơn node `TH4` lẫn wildcard đa node/TLS cho `TH8–TH10`), kiểm dữ liệu qua hàng đợi nội bộ và ghi SQLite WAL.
- [th5_common.py](th5_common.py), [schema.sql](schema.sql), [queries.md](queries.md) — quy tắc kiểm dữ liệu, định nghĩa bảng/chỉ mục và các câu lệnh SQL truy vấn.
- [query_timerange.py](query_timerange.py) — truy vấn theo `device_id` và khoảng thời gian, xuất JSON/CSV và vẽ biểu đồ Matplotlib.
- [concurrency_test.py](concurrency_test.py) và [tests/test_core.py](tests/test_core.py) — công cụ đo tải đọc nặng song song và bộ unit test tự động.
- **Minh chứng thực nghiệm từ dữ liệu thật của mô hình nhà kính (28/11/2026):**
  - Tệp SQLite cục bộ `data/telemetry.db` (đã xuất toàn văn bản ghi ra `query_export.csv` và JSON), [logs/greenhouse_ingest_20261128_123821_part1.jsonl](logs/greenhouse_ingest_20261128_123821_part1.jsonl), [logs/greenhouse_ingest_20261128_123821_part2.jsonl](logs/greenhouse_ingest_20261128_123821_part2.jsonl) — nhật ký thu nhận JSONL (27 bản ghi thật từ nhà kính).
  - [data/chart.png](data/chart.png) và [data/query_export.csv](data/query_export.csv) — biểu đồ và CSV xuất từ kết quả truy vấn.
  - [data/before_restart.json](data/before_restart.json) và [data/after_restart.json](data/after_restart.json) — kết quả truy vấn trước và sau khi dừng/khởi động lại cả dịch vụ thu nhận lẫn container Broker.
  - [data/baseline.json](data/baseline.json) và [data/loaded.json](data/loaded.json) — số liệu đo độ trễ ghi khi không có và khi có tiến trình đọc nặng chạy song song.

![Biểu đồ dữ liệu nhà kính truy vấn từ SQLite](data/chart.png)

## 4.1 Quy tắc kiểm dữ liệu

Bộ kiểm dữ liệu trong [th5_common.py](th5_common.py) và ràng buộc `CHECK` trong [schema.sql](schema.sql) phân biệt rạch ròi giữa **bản ghi hợp lệ / thiếu giá trị hợp lệ (`null`)** và **bản ghi sai schema**:

1. **Bản ghi hợp lệ thực tế từ nhà kính (`status = "inserted"`):**
   ```json
   {"device_id":"node01","boot_id":"e2f01f81e8eaa187","seq":138,"uptime":414,"uptime_unit":"s","temp_unit":"C","hum_unit":"%","temp":28,"hum":47,"temp_valid":true,"hum_valid":true,"rssi":-58,"ledR":1,"state":"RUNNING","safety_checks":20701}
   ```
   - **Phân biệt "thiếu giá trị hợp lệ" với "bản ghi sai schema":**
     - *Thiếu giá trị cảm biến hợp lệ* (ví dụ cảm biến DHT11 đứt dây gửi `"temp": null, "temp_valid": false`): bản ghi vẫn **đúng cấu trúc schema** nên được **chấp nhận lưu vào DB** với cột `temp = NULL`, `temp_valid = 0`, `quality_reason = "temp:missing"` (tuyệt đối không đổi thành `0`, nhờ đó giá trị `0.0 °C` thật vẫn giữ được `temp_valid = 1`; trên biểu đồ các điểm `NULL` được đánh dấu vạch cam riêng).
     - *Giá trị ngoài dải vật lý hợp lý* (nhiệt độ ngoài $[-40, 100]\,^\circ\text{C}$ hoặc độ ẩm ngoài $[0, 100]\%$): **không tự ý sửa giá trị số**; giữ nguyên con số gốc trong DB để truy vết, hạ `temp_valid = 0` và gắn nhãn `temp:out_of_range` (vẽ dấu `x` đỏ trên đồ thị).
2. **Bản ghi sai schema bị từ chối (`status = "rejected"`, không ghi vào DB):**
   ```json
   {"device_id":"node01","seq":5,"uptime":15,"temp":null,"hum":47,"temp_unit":"C","hum_unit":"%","temp_valid":true,"hum_valid":true}
   ```
   - **Lý do từ chối:** Mâu thuẫn ngữ nghĩa `"temp": null` nhưng `"temp_valid": true` (vi phạm quy tắc `temp IS NOT NULL OR temp_valid = 0`). Các lỗi sai JSON, thiếu trường bắt buộc (`device_id`, `seq`, `uptime`, đơn vị...), sai đơn vị (`hum_unit != "%"`) hoặc sai kiểu dữ liệu (`seq < 1`, chuỗi thay vì số) cũng bị từ chối ngay và ghi lý do vào log JSONL.
3. **Quy tắc chống trùng:** Khóa chống trùng chính là chỉ mục duy nhất **`UNIQUE (device_id, boot_id, seq)`** với chính sách **`ON CONFLICT DO NOTHING` (giữ bản ghi đến đầu tiên)**. Nhờ kết hợp `boot_id` với `seq`, khi ESP32 khởi động lại từ `seq = 1` dữ liệu mới không bị nhận nhầm là trùng với phiên trước; còn bản tin phát lại trùng `(device_id, boot_id, seq)` bị bỏ qua an toàn (`status = "duplicate"`).

## 4.2 Kết quả truy vấn trước/sau restart

Sau khi thu trực tiếp 23 bản ghi liên tiếp (`seq = 137..159`) từ mô hình nhà kính vào `data/telemetry.db`, em chạy cùng một lệnh truy vấn với khoảng thời gian cố định trước và sau khi **dừng hẳn tiến trình `ingest_service.py` đồng thời dừng/khởi động lại container Docker `th4-broker-1`**:

```powershell
.\.venv\Scripts\python.exe query_timerange.py --db data\telemetry.db --device node01 `
  --start 2026-11-28T12:38:22.365+07:00 --end 2026-11-28T12:39:30.352+07:00 `
  --json data\before_restart.json --chart data\chart.png
```

- **Kết quả trước khi restart ([data/before_restart.json](data/before_restart.json)):**
  ```json
  {"device_id": "node01", "start_vn": "2026-11-28T12:38:22.365+07:00", "end_vn": "2026-11-28T12:39:30.352+07:00", "row_count": 23}
  ```
- **Kết quả sau khi restart ([data/after_restart.json](data/after_restart.json)):**
  ```json
  {"device_id": "node01", "start_vn": "2026-11-28T12:38:22.365+07:00", "end_vn": "2026-11-28T12:39:30.352+07:00", "row_count": 23}
  ```
- **Giải thích vì sao khớp tuyệt đối:** Cả hai file JSON đều trả về đúng **23 bản ghi (`seq = 137..159`)** và có mã băm **`SHA-256` trùng khớp 100%** (`67f510f06836104fedc343d5dc2c52bfc243bc449d121dd3c2fe82ee8ce63af8`) vì `ingest_service.py` mở tệp vật lý trên ổ đĩa với `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=FULL` và gọi `conn.commit()` sau mỗi bản ghi. Ngay sau khi bật lại `ingest_service.py` ([logs/greenhouse_ingest_20261128_123821_part2.jsonl](logs/greenhouse_ingest_20261128_123821_part2.jsonl)), dịch vụ tiếp tục ghi nối thêm 4 bản ghi mới (`seq = 175..178`, nâng tổng DB lên **27 bản ghi**) mà không làm ảnh hưởng 23 bản ghi cũ.

## 4.3 Thí nghiệm tải đồng thời

Trong lúc ESP32 nhà kính đang gửi đều đặn 1 bản tin / 3 giây vào `ingest_service.py`, em chạy [concurrency_test.py](concurrency_test.py) trong 2 chế độ (mỗi chế độ `30 giây` = `10` lượt ghi mới): `baseline` (không có truy vấn đọc) và `loaded` (một tiến trình riêng chạy vòng lặp liên tục câu lệnh quét toàn bảng `SELECT device_id, AVG(...), COUNT(*) FROM telemetry GROUP BY device_id` qua kết nối chỉ đọc `?mode=ro`):

| Chế độ (30 giây) | Bản ghi mới chèn vào DB | Độ trễ ghi TB (`mean`) | Độ trễ ghi `p95` | Độ trễ ghi `max` | Số truy vấn đọc nặng song song | Lỗi khóa DB (`query_errors`) |
|---|---:|---:|---:|---:|---:|---:|
| **`baseline`** ([baseline.json](data/baseline.json)) | `10 / 10` (`0` rớt) | **`6,364 ms`** | `6,732 ms` | `6,974 ms` | `0` | `0` |
| **`loaded`** ([loaded.json](data/loaded.json)) | `10 / 10` (`0` rớt) | **`5,774 ms`** | `6,080 ms` | `6,114 ms` | **`2.748.101` lượt** (`~0,0083 ms`/lượt) | **`0`** |

- **Kết luận về ảnh hưởng & cơ chế tách tải:** Ngay cả khi tiến trình đọc thực hiện tới **2,74 triệu lượt quét tổng hợp toàn bảng trong 30 giây**, độ trễ ghi bản tin MQTT mới hoàn toàn **không bị tăng hay nghẽn** (`mean = 5,774 ms`, `0` lỗi `SQLITE_BUSY`, `0` bản tin bị rơi). Đạt được điều này nhờ 3 lớp tách tải: (1) callback mạng chỉ đẩy bản tin vào `queue.Queue` RAM nội bộ để không chặn luồng keepalive MQTT; (2) kích hoạt **`PRAGMA journal_mode=WAL`** giúp `reader` đọc snapshot nhất quán mà không khóa `writer`; (3) các công cụ đọc (`query_timerange.py`, `concurrency_test.py`) mở kết nối riêng ở chế độ chỉ đọc `?mode=ro` kèm `busy_timeout = 5000 ms`.
- **Xử lý bản tin đến muộn (out-of-order / xả hàng đợi):** Khi ESP32 mất kết nối 39 giây rồi xả bù các mẫu từ hàng đợi, dịch vụ vẫn chấp nhận lưu đầy đủ miễn cặp `(device_id, boot_id, seq)` chưa tồn tại, giữ nguyên `uptime` gốc tại thời điểm đo trên mạch cùng `ts` nhận thực tế để phân biệt độ trễ truyền.

## 4.4 Đóng góp cá nhân

Em trực tiếp thiết kế bảng `telemetry` với các ràng buộc toàn vẹn `NULL`/`valid` khớp với payload Bài 4, chạy thu nhận dữ liệu thật trực tiếp từ mô hình nhà kính qua Broker Docker của Bài 4, thực hiện kiểm thử dừng/khởi động lại dịch vụ để đối chiếu `before_restart.json` – `after_restart.json`, xuất đồ thị `chart.png` và chạy phép đo tải đồng thời `baseline`/`loaded`. Công cụ AI (Antigravity) hỗ trợ chuẩn hóa mã kiểm tra dữ liệu trong `th5_common.py`, viết bộ unit test `tests/test_core.py` và tổng hợp báo cáo từ số liệu đo thực tế.
