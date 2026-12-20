# Truy vấn SQL mẫu và Kế hoạch thực thi — TH05

## 1. Truy vấn bản ghi của một thiết bị theo khoảng thời gian (`query_timerange.py`)

```sql
SELECT *
FROM telemetry
WHERE device_id = ?
  AND ts >= ?
  AND ts < ?
ORDER BY ts, id;
```

- Với truy vấn *"Lấy toàn bộ bản ghi của `node01` trong 1 giờ gần nhất"*, chương trình tính `end_ms = now_ms` và `start_ms = end_ms - 3600000`, sau đó truyền `('node01', start_ms, end_ms)`.
- Kế hoạch thực thi (`EXPLAIN QUERY PLAN`) xác nhận SQLite sử dụng trực tiếp chỉ mục kết hợp `idx_telemetry_device_ts (device_id, ts)` thay vì quét tuần tự toàn bảng:
  ```text
  SEARCH telemetry USING INDEX idx_telemetry_device_ts (device_id=? AND ts>=? AND ts<?)
  ```

## 2. Truy vấn đọc nặng quét toàn bảng (`concurrency_test.py`)

Dùng trong thí nghiệm đo tải đọc/ghi đồng thời (`--mode loaded`) trên kết nối chỉ đọc `?mode=ro`:

```sql
SELECT device_id,
       AVG(CASE WHEN temp_valid = 1 THEN temp END) AS avg_temp_c,
       AVG(CASE WHEN hum_valid  = 1 THEN hum  END) AS avg_hum_pct,
       COUNT(*) AS total_rows
FROM telemetry
GROUP BY device_id;
```

## 3. Chèn bản ghi chống trùng an toàn qua các lần khởi động lại (`th5_common.py`)

```sql
INSERT INTO telemetry (
    device_id, ts, seq, uptime, boot_id,
    temp, hum, temp_unit, hum_unit, temp_valid, hum_valid,
    quality_reason, raw_json, payload_hash,
    rain, rain_unit, rain_valid
) VALUES (
    :device_id, :ts, :seq, :uptime, :boot_id,
    :temp, :hum, :temp_unit, :hum_unit, :temp_valid, :hum_valid,
    :quality_reason, :raw_json, :payload_hash,
    :rain, :rain_unit, :rain_valid
)
ON CONFLICT(device_id, boot_id, seq) WHERE boot_id IS NOT NULL DO NOTHING;
```
