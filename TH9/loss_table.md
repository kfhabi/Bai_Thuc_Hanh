# TH09 — Bảng đối chiếu mất / trùng sau 120 giây mất Wi-Fi (đo thật trên mô hình nhà kính)

- Firmware: [`firmware/src/buffer_node.cpp`](firmware/src/buffer_node.cpp) (`-DTH9_UNO_SENSOR`, DHT11 qua Uno I²C `0x08`), node `node02`, chu kỳ lấy mẫu 3 s, bộ đệm RAM vòng 64 mẫu.
- Kênh truyền: MQTT TLS `172.16.51.0:8883` (broker `th8-broker-1`, tài khoản `node02`) → `TH5/ingest_service.py` (tài khoản `ingest-service`) → SQLite WAL `TH5/data/telemetry.db`.
- Cách gây sự cố: gửi ký tự `o` qua Serial `COM3` → ESP32 `net.stop()` + `WiFi.disconnect()` đột ngột (không gửi `DISCONNECT`) trong đúng 120 s.
- Công cụ đối chiếu: [`measure_outage.py`](measure_outage.py) `--serial-log log_disconnect.txt --ingest-log ingest_outage_log.txt`.

## Kết quả

| Chỉ số | Giá trị |
| --- | --- |
| `device_id` / `boot_id` | `node02` / `6f3569a3caf867ec` |
| Mốc `outage_start` → `outage_end` (uptime ESP32) | `6340 ms` → `126344 ms` |
| Thời lượng mất mạng | **`120004 ms`** |
| Dải `seq` phát sinh trong lúc mất mạng | `3 … 42` |
| Số mẫu phát sinh (`generated`) | **40** |
| Bị bỏ do đầy bộ đệm (`buffer_full_dropped`) | **0** (40 < 64) |
| Số mẫu duy nhất bộ thu nhận được (`received_unique`) | **40** |
| Mất (`lost`) | **0** |
| Trùng (`duplicate`) | **0** |
| Thời gian kết nối lại TLS sau khi có Wi-Fi (`reconnect_ms`) | `1177 ms` |

## Mốc LWT trên `sv23110186/node02/status` (giờ Việt Nam)

| Thời điểm | Payload | Ý nghĩa |
| --- | --- | --- |
| `14:34:27.770` | — | ESP32 in `outage_start` (ngắt đột ngột) |
| `14:34:49.407` | `{"online":false,"reason":"lwt"}` | Broker hết hạn keepalive (15 s × 1,5) và tự phát Last Will, **21,6 s** sau khi ngắt |
| `14:36:27.432` | — | ESP32 in `outage_end`, bật lại Wi-Fi |
| `14:36:28.689` | `{"online":true}` | Node kết nối lại TLS và báo online, sau đó xả FIFO 40 mẫu theo đúng thứ tự `seq` |

Minh chứng gốc: [log_disconnect.txt](log_disconnect.txt) (Serial `COM3` + LWT + báo cáo `measure_outage.py`), [ingest_outage_log.txt](ingest_outage_log.txt) (JSONL bộ thu), [status_lwt_log.txt](status_lwt_log.txt) (topic trạng thái).

> **Ghi chú về lần chạy thử đầu tiên (đã loại bỏ):** lần chạy đầu cho `lost = 28`. Log broker cho thấy broker đã nhận và chuyển đủ 40 bản tin; nguyên nhân là script điều phối mở `ingest_service.py` với `stdout=PIPE` nhưng không đọc, khiến bộ đệm pipe đầy và luồng ghi DB bị treo. Sau khi đổi sang `DEVNULL`, chạy lại toàn bộ thí nghiệm từ đầu (boot mới) cho kết quả ở bảng trên.
