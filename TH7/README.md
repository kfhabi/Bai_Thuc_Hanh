# Bài 7 — Thiết lập luật tự động

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

Bộ luật tự động chạy trên PC đọc số đo mới nhất của **mô hình nhà kính** từ cơ sở dữ liệu Bài 5, ra quyết định theo dải trễ **Hysteresis** kết hợp kiểm tra độ tươi dữ liệu và gửi lệnh có `cmd_id` qua dịch vụ Bài 6 xuống ESP32, trong đó **node ESP32 luôn giữ khóa an toàn cuối cùng (FSM Bài 3)**.

## File trong repo này

- [rule/rule_engine.py](rule/rule_engine.py) — mã nguồn bộ luật tự động Hysteresis, kiểm tuổi mẫu (`max_age_ms = 7000 ms`), giới hạn chạy (`run_limit_sec = 5.0 s`), khoảng nghỉ tối thiểu (`min_gap_sec = 6.0 s`) và phân xử chế độ `auto` / `manual`.
- [run_rule.py](run_rule.py) — khởi chạy máy chủ điều khiển Bài 6 tích hợp `RuleEngine` và ghi toàn bộ nhật ký quyết định.
- **Minh chứng thực nghiệm trực tiếp trên mô hình nhà kính (28/11/2026):**
  - [decision_log.txt](decision_log.txt) — nhật ký JSONL ghi đầy đủ mọi quyết định của luật (`auto_condition`, `auto_start`, `auto_stop`, `ack_matched`).
  - [log_3cases.txt](log_3cases.txt) — kết quả và trích lục sự kiện của đủ 3 ca bắt buộc (*Đủ điều kiện*, *Chưa đủ điều kiện*, *Đang khóa an toàn `FAULT`*).
  - [log_mode_switch.txt](log_mode_switch.txt) — kết quả kiểm thử tranh chấp nguồn lệnh `auto` / `manual` (`409 Conflict` với `START` thủ công, ưu tiên tuyệt đối cho `STOP` thủ công, và tự động `auto_handoff_stop` khi chuyển `auto -> manual`).

## 5.1 Luật chạy ở đâu, khóa an toàn ở đâu?

```mermaid
flowchart LR
    DB[(SQLite WAL Bài 5)] -->|Đọc mẫu mới nhất mỗi 0.5s| RE["RuleEngine trên PC\n(Hysteresis + Kiểm tuổi <= 7s + Phân xử Auto/Manual)"]
    UI[Người vận hành / API] -->|POST /api/commands, /api/mode| SVC[CommandService Bài 6]
    RE -->|START / STOP có cmd_id| SVC
    SVC -->|MQTT cmd retain=false| NODE["ESP32 SafetyTask trên nhà kính\n(Chốt chặn cuối: FSM STOPPED/RUNNING/FAULT + Timeout 5s)"]
    NODE -->|GPIO13/12 MOSFET| LED[Dải LED 12V nhà kính]
    NODE -->|MQTT ack| SVC
```

- **Luật tự động chạy trên dịch vụ PC ([rule/rule_engine.py](rule/rule_engine.py)):** Kiểm tra đồng thời 5 điều kiện trước khi phát lệnh `START`: (1) chế độ `mode == "auto"`, (2) dữ liệu hợp lệ (`temp_valid && hum_valid`, không `null`, trong dải vật lý) và còn mới (`age_ms <= 7000 ms`), (3) trạng thái node báo về là `STOPPED` (không ở `FAULT`), (4) cờ Hysteresis `armed == True` và `temp >= start_temp`, (5) cách lần phát lệnh trước ít nhất `min_gap_sec = 6.0 s`. Luật không bao giờ gửi lặp lệnh `START` ở mỗi chu kỳ đọc để kéo dài thời gian chạy, và chủ động phát `STOP` khi hết `run_limit_sec = 5.0 s`, khi nhiệt độ hạ xuống `<= stop_temp` hoặc khi dữ liệu mất hợp lệ.
- **Khóa an toàn cuối cùng nằm ngay tại node ESP32 ([TH6/firmware/src/main.cpp](../TH6/firmware/src/main.cpp) + [common/fsm_safety.h](../common/fsm_safety.h)):**
  - **Vì sao thiết kế này đúng hơn để luật trên server điều khiển trực tiếp tải mà không qua FSM tại node?** Nếu quá trình tự động đang bật tải mà rớt Wi-Fi, sập Broker hoặc treo tiến trình Python trên PC, lệnh `STOP` từ server sẽ không bao giờ tới được mạch. Nhờ `SafetyTask` (chu kỳ `20 ms`) nằm ngay trên ESP32, mạch công suất vẫn tự ngắt đúng hạn `5000 ms` và tự khóa cứng sang `FAULT` nếu mất cảm biến Uno `0x08` quá `7000 ms`.
- **Giải quyết tranh chấp Tự động / Thủ công ([log_mode_switch.txt](log_mode_switch.txt)):**
  1. Khi đang ở `mode = "auto"`, lệnh `START` thủ công bị chặn rõ ràng tại API với **`HTTP 409 Conflict` (`reason = "mode_conflict"`, `cmd_id = "824235c8-..."`)** để không có hai nguồn lệnh cùng bật tải.
  2. Lệnh **`STOP` thủ công luôn được cho phép và ưu tiên thực thi ngay lập tức** (`HTTP 202` → `confirmed`, `cmd_id = "aaa6a1fc-..."`) đồng thời hạ `armed = False`.
  3. Khi chuyển từ `auto` sang `manual` ngay giữa lúc chu kỳ tự động đang chạy (`cmd_id = "944072f8-..."`), `RuleEngine` lập tức phát lệnh dừng bàn giao **`auto_handoff_stop` (`cmd_id = "78b7a739-..."`)** và xóa phiên tự động. Việc đổi chế độ không bao giờ xóa khóa `FAULT` của node.

## 5.2 Kết quả 3 ca thử và dao động quanh ngưỡng

Toàn bộ kết quả thực tế trên mô hình nhà kính (nhiệt độ phòng đo từ Uno `0x08` là **`27,6 °C`**, độ ẩm **`45 %RH`**) được ghi trong [log_3cases.txt](log_3cases.txt) và [decision_log.txt](decision_log.txt):

1. **Ca 2 — Chưa đủ điều kiện (`start_temp = 32.0 °C, stop_temp = 30.0 °C`):**
   - Với `temp = 27.6 °C < 32.0 °C`, luật ghi nhận `{"event": "auto_condition", "condition": "below_start_threshold", "temp": 27.6, "armed": true}` và **không phát bất kỳ lệnh `START` nào** (`auto_commands_issued = []`).
2. **Ca 1 & Thử dải trễ Hysteresis chống đóng cắt liên tục (`start_temp = 27.0 °C, stop_temp = 25.0 °C`, dải trễ $\Delta T = 2,0\,^\circ\text{C}$, `min_gap_sec = 6,0 s`):**
   - Ngay khi nhiệt độ thực `27,6 °C >= 27,0 °C` kèm dữ liệu tươi (`sample_age_ms = 2591 ms <= 7000 ms`) và node ở `STOPPED`, luật phát duy nhất 1 lệnh **`auto_start` (`cmd_id = "0e45a6bb-..."`)** → ESP32 bật dải LED nhà kính và xác nhận `confirmed` (`state = "RUNNING"`), đồng thời luật hạ `armed = false`.
   - Sau đúng `5,0 giây` (`run_time_limit`), luật phát **`auto_stop` (`cmd_id = "4f73f9fd-..."`)** → `confirmed` (`state = "STOPPED"`).
   - **Kiểm chứng chống bật/tắt liên tục quanh ngưỡng:** Sau khi dừng, mặc dù nhiệt độ `27,6 °C` vẫn cao hơn ngưỡng kích hoạt `27,0 °C` (tương đương vùng dao động giữa `stop_temp = 25,0 °C` và `start_temp = 27,0 °C`), vì `27,6 °C` chưa giảm xuống `<= 25,0 °C` nên `armed` giữ nguyên `false` — luật **không bật lại tải liên tục**. Chỉ sau khi ngưỡng dừng được đưa lên `stop_temp = 29,0 °C` (`27,6 <= 29,0` làm mát qua dải trễ → đặt lại `armed = true`) và qua đủ thời gian nghỉ `min_gap_sec = 6,0 s`, chu kỳ tự động kế tiếp mới được phép kích hoạt (`cmd_id = "944072f8-..."`).
3. **Ca 3 — Node đang khóa an toàn `FAULT` (luật tự động không vượt qua được khóa Bài 3):**
   - Khi kích hoạt lỗi trên ESP32, node chuyển sang `state = "FAULT", ledR = 0`. Thử gửi lệnh `START` (`cmd_id = "f245f858-..."`) bị chính `SafetyTask` trên ESP32 bác bỏ với `ack`: **`{"result": "rejected", "reason": "fault_locked", "state": "FAULT"}`**.
   - Ngay cả sau khi cảm biến đọc hợp lệ trở lại (`temp = 27.6 °C >= 27.0 °C`, `valid = true`, `armed = true`) nhưng node vẫn đang chốt ở trạng thái `FAULT` (chưa `RESET`), khi bật `mode = "auto"`, `RuleEngine` lập tức chặn và ghi log:
     ```json
     {"time": "2026-11-28T13:41:07.434+07:00", "event": "auto_condition", "condition": "fault_locked", "temp": 27.6, "hum": 45.0, "sample_age_ms": 724, "seq": 4, "state": "FAULT", "armed": true, "start_temp_c": 27.0, "stop_temp_c": 25.0}
     ```
   - Chỉ sau khi gửi lệnh thủ công `RESET` (`cmd_id = "c3fb72ad-..."` → `confirmed`, `reason = "fault_reset"`, `state = "STOPPED"`), khóa lỗi tại node mới được gỡ an toàn.

## 5.3 Đóng góp cá nhân

Em trực tiếp tích hợp và chạy kiểm thử `RuleEngine` với mô hình nhà kính thật, thử nghiệm thay đổi ngưỡng để kiểm chứng kích hoạt tự động, tự dừng hết giờ, giữ trễ Hysteresis, thử tranh chấp lệnh `START/STOP` thủ công khi đang ở chế độ tự động và kiểm chứng chặn khóa `FAULT` hai lớp (tại luật trên PC và tại `SafetyTask` trên ESP32). Công cụ AI (Antigravity) hỗ trợ đóng gói lớp `RuleEngine` gọn nhẹ và trích xuất nhật ký kiểm chứng `decision_log.txt`, `log_3cases.txt`, `log_mode_switch.txt`.

### Lệnh chạy lại

```powershell
$env:TH6_MQTT_PASSWORD = Read-Host "Mật khẩu MQTT" -MaskInput
$env:TH6_API_TOKEN = Read-Host "Token điều khiển" -MaskInput
..\TH5\.venv\Scripts\python.exe run_rule.py --host 172.16.51.0 --db ..\TH5\data\telemetry.db --log decision_log.txt
```
