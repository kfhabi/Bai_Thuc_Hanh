# Bài 6 — Xây giao diện giám sát, điều khiển

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

Hệ thống giám sát đọc dữ liệu thật của **mô hình nhà kính** từ SQLite Bài 5, hiển thị độ tươi dữ liệu và thực thi vòng lệnh khép kín **`cmd_id` ↔ `ack`** bất đồng bộ qua Broker MQTT tới máy trạng thái an toàn trên ESP32, kèm kiểm quyền Bearer token tại tầng REST API.

## File trong repo này

- [dashboard/index.html](dashboard/index.html) và [dashboard/dashboard.js](dashboard/dashboard.js) — giao diện web hiển thị số đo mới nhất, cảnh báo mất dữ liệu mới (`> 30 s`), biểu đồ lịch sử và bảng theo dõi 4 trạng thái lệnh.
- [api/server.py](api/server.py) — máy chủ HTTP đọc SQLite ở chế độ chỉ đọc (`?mode=ro`), kiểm quyền Bearer token (`hmac.compare_digest`), cấp mã `cmd_id` (UUIDv4), gửi lệnh `retain = false` và khớp `ack` / `ack_timeout` (`5 s`) / `late_ack`.
- [firmware/](firmware/) ([src/main.cpp](firmware/src/main.cpp)) — firmware FreeRTOS trên ESP32 nhận lệnh qua `sv23110186/node01/cmd`, lưu vòng 16 `cmd_id` gần nhất chống thực thi lặp lại lệnh trùng (không đặt lại bộ đếm thời gian chạy an toàn `5000 ms`) và phát xác nhận lên `sv23110186/node01/ack`.
- **Minh chứng thực nghiệm trực tiếp trên mô hình nhà kính (28/11/2026):**
  - [cmd_ack_log.txt](cmd_ack_log.txt) — nhật ký đầy đủ phía API và khung tin MQTT thô `cmd` / `ack` điều khiển dải đèn LED nhà kính (`GPIO13/12` + `LED_R GPIO26`), chống trùng `duplicate: true` và từ chối an toàn tại node.
  - [log_timeout.txt](log_timeout.txt) — minh chứng ca node tạm ngưng không gửi `ack`, chuyển đúng sang `expired` (`ack_timeout`) sau `5 giây` và không tự bật lại lệnh cũ khi node khởi động lại.
  - [log_denied.txt](log_denied.txt) — minh chứng ca thiếu/sai Bearer token bị chặn ngay tại API (`HTTP 403 Forbidden`, `0` gói MQTT phát đi).

### Luồng điều khiển từ giao diện tới cơ cấu chấp hành

```mermaid
sequenceDiagram
    participant UI as Dashboard (Browser)
    participant API as REST API (server.py)
    participant MQ as Mosquitto Broker
    participant ESP as ESP32 SafetyTask (Node01)

    UI->>API: POST /api/commands {cmd: "START"} + Bearer Token
    alt Sai hoặc thiếu Token
        API-->>UI: 403 Forbidden (status=rejected, reason=invalid_token)
    else Token hợp lệ
        API->>MQ: Publish sv23110186/node01/cmd {cmd_id, cmd, retain=false}
        API-->>UI: 202 Accepted (status=pending, cmd_id)
        alt Nhận ACK khớp node01 + cmd_id trong <= 5s
            MQ->>ESP: Giao bản tin lệnh
            ESP->>ESP: Kiểm dedup 16 slot & FSM Bài 3 -> Ghi GPIO
            ESP->>MQ: Publish sv23110186/node01/ack {cmd_id, result, state}
            MQ->>API: Giao bản tin ACK
            UI->>API: GET /api/commands/{cmd_id}
            API-->>UI: status=confirmed (executed) hoặc rejected (fault_locked / already_running)
        else Quá 5s chưa nhận ACK
            API->>API: Đánh dấu status=expired (reason=ack_timeout)
            UI->>API: GET /api/commands/{cmd_id}
            API-->>UI: status=expired (nếu ACK tới muộn sau đó -> ghi nhận late_ack)
        end
    end
```

## 5.1 Trạng thái giao diện

Giao diện trong [dashboard/index.html](dashboard/index.html) hiển thị giá trị thiếu (`null`) là `--` (không đổi thành `0`), đổi nhãn sang **"Dữ liệu đã cũ / chưa nhận mẫu mới"** khi `age_ms > 30000 ms`, và phân biệt rõ **4 trạng thái của mỗi lệnh** theo `cmd_id`:

1. **Đang chờ (`pending` — nhãn xanh dương):** Server đã kiểm quyền hợp lệ và gửi bản tin lệnh (`retain = false`) lên Broker (`HTTP 202 Accepted`), chưa nhận `ack` từ node. Giao diện **không báo thành công** ở bước này.
2. **Đã xác nhận (`confirmed` — nhãn xanh lá):** Nhận được bản tin trên `sv23110186/node01/ack` có đúng `device_id = "node01"`, đúng `cmd_id` và `result = "executed"`. *(Lưu ý: `ack` xác nhận firmware đã áp dụng mức điều khiển ra chân GPIO/MOSFET của node, chưa tự chứng minh lưu lượng vật lý nếu chưa có cảm biến dòng chảy độc lập).*
3. **Quá hạn (`expired` — nhãn vàng cam):** Quá hạn `5 giây` kể từ lúc gửi mà chưa nhận được `ack` (`reason = "ack_timeout"`).
   - **Vì sao `timeout` không có nghĩa là thiết bị đã tắt, mà chỉ có nghĩa là "chưa xác nhận"?** Vì gói tin có thể bị rớt ở chiều phản hồi (`ESP32 -> Broker -> API`) **sau khi** ESP32 đã bật tải thành công, hoặc gói tin bị trễ mạng Wi-Fi. Nếu mặc định coi timeout là "đã tắt" sẽ dẫn tới đánh giá sai trạng thái an toàn hoặc tự động phát lặp lệnh bật mới gây nguy hiểm. Khi `ack` đến muộn sau mốc 5 giây, `server.py` đối chiếu đúng `cmd_id` và ghi bổ sung vào trường `late_ack` (`ack_late`) chứ không tự gửi lại lệnh.
4. **Bị từ chối (`rejected` — nhãn đỏ):** Bị chặn ngay tại API (`invalid_token`, `mode_conflict`, `broker_unavailable`) hoặc bị `SafetyTask` tại ESP32 từ chối vì an toàn (`fault_locked`, `sensor_invalid`, `already_running`).

### Còi khi lệnh bật bơm không vào RUNNING

ESP32 phát còi một lần sau **2 lần liên tiếp** nhận được lệnh START/PUMP_ON đủ điều kiện nhưng FSM không chuyển sang `RUNNING`. Lệnh bị chặn có chủ đích vì đang nghỉ, khóa lỗi, cảm biến lỗi hoặc nút dừng được nhấn không tính là lỗi khởi động; lần chạy thành công, STOP hoặc RESET sẽ xóa bộ đếm. Cảnh báo này dựa trên trạng thái điều khiển của ESP32, không đo được nước có thực sự chảy hay không. Mất ACK sau khi bơm đã vào `RUNNING` không tự bật còi; muốn phát hiện bơm kẹt/hết nước cần thêm cảm biến lưu lượng hoặc dòng điện.

## 5.2 Kết quả ba ca thử trên mô hình nhà kính

1. **Ca 1 — Lệnh hợp lệ nhận ACK thật, chống trùng `cmd_id` và từ chối an toàn tại node ([cmd_ack_log.txt](cmd_ack_log.txt)):**
   - Gửi `START` hợp lệ (`cmd_id = "9c2b3713-78f8-4f00-8c95-445fc24aac5d"`): API trả `202 Accepted` (`pending`); sau **`166 ms`**, ESP32 bật dải đèn LED nhà kính và trả `ack` khớp mã lệnh → chuyển sang **`confirmed`** (`state = "RUNNING"`).
   - Phát lặp lại đúng `cmd_id = "9c2b3713-..."` lên topic `cmd`: bộ nhớ vòng 16 slot trên ESP32 nhận diện ngay và trả `{"result":"executed","duplicate":true,"state":"RUNNING"}` mà không thực thi lại hay đặt lại giới hạn chạy `5 giây`.
   - Gửi tiếp một lệnh `START` mới (`cmd_id = "fa4349c8-..."`) khi tải đang chạy: ESP32 trả `ack` từ chối → trạng thái lệnh chuyển sang **`rejected` (`reason = "already_running"`)**. Gửi `STOP` (`cmd_id = "b3fcb324-..."`) → nhận `ack` chuyển sang **`confirmed` (`state = "STOPPED"`)** sau **`71 ms`**.
2. **Ca 2 — Không có ACK / Quá hạn `5 giây` ([log_timeout.txt](log_timeout.txt)):**
   - Giữ chân `EN` để tạm dừng ESP32 trong khi Broker vẫn chạy, gửi `START` (`cmd_id = "20b425df-3ba3-461f-8d1b-e83bd8635aa7"`): tại `+1,0 s` trạng thái là `pending`; đúng sau hạn `5,0 s`, lệnh chuyển sang **`status = "expired", reason = "ack_timeout"`**. Khi thả reset cho ESP32 nối lại mạng (`boot_id = "932d1caa86d7d6d9"`), nhờ lệnh gửi với `retain = false`, node giữ nguyên `state = "STOPPED", ledR = 0`, không tự thực thi lại lệnh cũ.
3. **Ca 3 — Tài khoản / Token thiếu quyền ([log_denied.txt](log_denied.txt)):**
   - Hành động thử: gọi thẳng `POST /api/commands` với `{"cmd":"START"}` khi **(a)** không gửi header `Authorization` và **(b)** gửi sai token `Bearer wrong-token-123`.
   - Phản hồi từ API: cả hai đều bị chặn ngay lập tức với **`HTTP 403 Forbidden`** (`{"status": "rejected", "reason": "invalid_token"}`), ghi sự kiện `api_denied` vào [cmd_ack_log.txt](cmd_ack_log.txt); log giám sát Broker xác nhận **`0` gói tin MQTT** được phát xuống `sv23110186/node01/cmd` và node giữ nguyên `STOPPED`.
   - **Vì sao ẩn nút trên giao diện không thay thế được kiểm quyền phía server?** Mã HTML/JS chạy trên trình duyệt hoàn toàn nằm phía client: bất kỳ ai cũng có thể mở DevTools sửa DOM bỏ thuộc tính `disabled` hoặc dùng `curl` / script gọi thẳng tới endpoint HTTP `/api/commands`. Chỉ kiểm tra xác thực/phân quyền trên server trước khi publish MQTT mới thực sự bảo vệ được cơ cấu chấp hành.

## 5.3 Đóng góp cá nhân

Em trực tiếp chạy kết nối toàn tuyến từ mô hình nhà kính (`Uno 0x08` + ESP32 `COM3`) → Broker Docker → `TH5/ingest_service.py` → `TH6/api/server.py` và Dashboard, thực hiện đủ 3 ca kiểm thử (điều khiển có `ack`, tạm dừng mạch thử `expired` 5 giây, thử gọi API sai token `403`) và thu bộ log đối chiếu. Công cụ AI (Antigravity) hỗ trợ hoàn thiện mã giao diện `dashboard/`, vòng khớp `cmd_id`/`late_ack` trong `api/server.py` và bộ lọc chống trùng 16 `cmd_id` trên firmware ESP32.

### Lệnh chạy lại

```powershell
$env:TH6_MQTT_PASSWORD = Read-Host "Mật khẩu MQTT" -MaskInput
$env:TH6_API_TOKEN = Read-Host "Token điều khiển" -MaskInput
..\TH5\.venv\Scripts\python.exe api\server.py --host 172.16.51.0 --db ..\TH5\data\telemetry.db --log cmd_ack_log.txt
```
