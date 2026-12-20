# Bài 3 – Điều khiển thiết bị an toàn

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân theo thông báo của giảng viên**

Chương trình điều khiển cơ cấu chấp hành trên **mô hình nhà kính** (`FARM_HOUSE`) thông qua mạch công suất MOSFET với máy trạng thái 3 trạng thái **DỪNG (`STOPPED`) · CHẠY (`RUNNING`) · LỖI (`FAULT`)**, điều rộng xung **PWM**, **ngắt ngoài** chống dội phần mềm và **Timer phần cứng `100 ms`**, kết hợp kiểm tra dữ liệu cảm biến thật từ Arduino Uno (`0x08`).

## File trong repo này

- [src/main.cpp](src/main.cpp), [include/th3_core.h](include/th3_core.h) (trỏ tới [`../common/fsm_safety.h`](../common/fsm_safety.h)) và [platformio.ini](platformio.ini) – firmware máy trạng thái an toàn, PWM, ISR nút nhấn và Timer phần cứng.
- [figures/fsm_diagram.png](figures/fsm_diagram.png) – sơ đồ máy trạng thái 3 trạng thái và đường về trạng thái an toàn ưu tiên cao nhất.
- [data/greenhouse/TH03-house-full-20261128-120653-serial.log](data/greenhouse/TH03-house-full-20261128-120653-serial.log) và [CSV sự kiện](data/greenhouse/TH03-house-full-20261128-120653-events.csv) – log Serial đầy đủ của lượt chạy trên mô hình nhà kính có nguồn 12 V và Uno `0x08` (`PWM 25/50/100%`, Ca 1, Ca 2 timeout `10 s`, Ca 3 lỗi lệnh/đầu vào, `BUSY` và Timer `100 ms`).
- [data/greenhouse/TH03-house-pwm-led-d3.mp4](data/greenhouse/TH03-house-pwm-led-d3.mp4) – video quay thực tế 3 mức sáng PWM qua lồng kính; [CSV bấm nút BOOT 10 lần](data/greenhouse/TH03-house-boot-usb-20261116-161618-970635-events.csv).
- [figures/TH03-house-full-20261128-120653-timing-summary.md](figures/TH03-house-full-20261128-120653-timing-summary.md) – báo cáo thống kê chu kỳ Timer phần cứng `100 ms` và `millis()`.
- [KET_QUA_THU_NGHIEM.md](KET_QUA_THU_NGHIEM.md), [CONTRIBUTIONS.md](CONTRIBUTIONS.md) – bảng tổng hợp ca thử và đóng góp cá nhân.

![Sơ đồ máy trạng thái trên mô hình nhà kính](figures/fsm_diagram.png)

## 4.1 Cấu hình phần cứng

Đối chiếu trang 4 sơ đồ mạch [farm_house_schematic_rev1.0.1.pdf](../../farm_house_schematic_rev1.0.1.pdf), ESP32 **không cấp dòng trực tiếp cho tải** mà điều khiển qua tầng đệm công suất cách ly dòng tải:

| Nhánh mạch trên nhà kính | Đường tín hiệu từ GPIO tới tải | Nguồn cấp tải & mức an toàn |
|---|---|---|
| **Dải LED chiếu sáng (`J11` / `J13`)** | **ESP32 `GPIO13` (`J11`) / `GPIO12` (`J13`)** → IC đệm cổng **`U11/U12 N531`** → cực G của **MOSFET kênh N `Q10/Q11 30N06`** (kèm diode chống ngược áp **`D9/D10 DSK115`**) → dải LED 12 V | Nguồn **`VDC 12 V`** từ mạch nguồn ngoài; mức `LOW` (`duty = 0`) → MOSFET ngắt, **tải tắt** |
| **Đèn báo trạng thái `LED_R` (`D3`)** | **ESP32 `GPIO26`** → `R14 (1 kΩ)` (có `R15 = 10 kΩ` kéo xuống `GNDD`) → cực B của **transistor NPN `Q6 MMBT3904`** → `D3` + `R9 (1 kΩ)` | Nguồn **`+5 V`** trên bo; mức `LOW` → `Q6` ngắt, **LED tắt** |
| **Khóa an toàn máy bơm (`MOTOR1`)** | **ESP32 `GPIO17 = HIGH`, `GPIO15 = LOW`** thông qua `uno_dht::safePumpOff()` ngay dòng đầu `setup()` | Mạch bơm trên mô hình kích mức thấp ở `GPIO17`: nếu để chân nổi chưa nạp code điều khiển, `GPIO17` bị kéo thấp làm **bơm tự chạy** khi cấp nguồn 12 V; khóa `GPIO17 = HIGH` giữ bơm tắt hoàn toàn |

Log khởi động thực tế trên mô hình nhà kính ([TH03-house-full-20261128-120653-serial.log](data/greenhouse/TH03-house-full-20261128-120653-serial.log)) xác nhận ngay lúc cấp nguồn (`53–69 ms`), đầu ra về `duty=0`, trạng thái `STOPPED`, và cảm biến Uno `0x08` sẵn sàng (`uno_0x08=online`, `sensor_valid=1`):

```text
53,output,"duty=0"
57,boot,"TH03 greenhouse; actuator_gpio=13 uno_0x08=online state=STOPPED"
69,status,"state=STOPPED reason=boot pin=13 duty=0 selected=128 uno_detected=1 sensor_valid=1 ... timeout_ms=10000"
```

## 4.2 Ngắt ngoài

- **Chân nút & cấu hình:** Nút **`BOOT` (`GPIO0`)** của ESP32 với `INPUT_PULLUP`, gắn ngắt cạnh xuống `attachInterrupt(..., onButtonIsr, FALLING)`.
- **Công việc duy nhất của ISR:** Hàm `onButtonIsr()` đặt trong `IRAM_ATTR` **chỉ tăng duy nhất một biến đếm `volatile uint32_t rawButtonEdges`** (tuyệt đối không gọi `Serial`, không `delay()` trong ISR).
- **Cách chống dội:** Chống dội **bằng thời gian (`35 ms`)** tại vòng lặp chính `serviceButton()`: chỉ ghi nhận một lần nhấn hợp lệ (`debouncedPresses`) khi mức nhấn `LOW` giữ ổn định liên tục tối thiểu `35 ms`.
- **Số liệu đếm thực tế (10 lần bấm nút rõ ràng):**
  - **Trên mô hình nhà kính** ([CSV sự kiện `f5c5a900-1`](data/greenhouse/TH03-house-boot-usb-20261116-161618-970635-events.csv)): bấm vật lý **10 lần** → bộ đếm ISR thô trước chống dội ghi nhận **`13` cạnh xuống** (dư 3 cạnh dội cơ khí), bộ đếm sau chống dội `35 ms` ghi nhận đúng **`10/10` lần nhấn hợp lệ**.
  - **Đối chiếu thêm trên kit khi không tải / có tải** ([IN01](data/TH03-IN01-LOAD-OFF-status.log), [IN02](data/TH03-IN02-LOAD-ON-status.log)): bấm **10 lần** → ISR thô đếm `+12` cạnh (`LOAD OFF`) và `+16` cạnh (`LOAD ON`), sau chống dội đều ra đúng **`+10` lần nhấn**.
  - **Khi CPU bận đọc cảm biến:** Lệnh `BUSY` giữ vòng lặp đọc I²C `0x08` liên tục suốt `5000 ms` (`8934` lượt đọc I²C liên tiếp trong log `41790,busy_test,...`) khi tải đang `STOPPED`; nhờ cơ chế ngắt phần cứng độc lập với `loop()`, ISR vẫn sẵn sàng bắt mọi cạnh xuống trên `GPIO0`.

## 4.3 Timer phần cứng và PWM

- **Cấu hình Timer phần cứng:** `timerBegin(0, 80, true)` chia xung nhịp `APB 80 MHz` cho `80` được bộ đếm `1 MHz` (`1 tick = 1 µs`), đặt ngưỡng tự nạp `100000 tick` = **`100 ms`** (`100000 µs`). ISR `onTimerIsr()` chỉ tăng `volatile uint32_t timerTicks`.
- **Kết quả đo chu kỳ thực tế trên mô hình nhà kính** ([báo cáo phân tích Timer](figures/TH03-house-full-20261128-120653-timing-summary.md)):

| Điều kiện | Cơ chế lập lịch | Số khoảng | Min (ms) | Trung bình (ms) | Max (ms) | Độ lệch trung bình so với `100 ms` |
|---|---|---:|---:|---:|---:|---:|
| **`LOAD OFF`** | **Timer phần cứng** | 151 | `99,996` | **`100,000000`** | `100,004` | **`0,000000 ms`** (`pending_max = 1`) |
| **`LOAD OFF`** | `millis()` tại `loop` | 151 | `100,000` | `100,000013` | `100,002` | `+0,000013 ms` |
| **`LOAD ON`** *(tải bận 3 ms/vòng + ADC + Uno)* | **Timer phần cứng** | 151 | `97,117` | **`100,002642`** | `101,561` | **`+0,002642 ms`** (không trôi tích lũy) |
| **`LOAD ON`** *(tải bận 3 ms/vòng + ADC + Uno)* | `millis()` (`last = now`) | 150 | `100,258` | **`100,346133`** | `101,518` | **`+0,346133 ms` / chu kỳ** |

- **Nhận xét đối chiếu với `millis()` ở Bài 2:** Khi CPU có tải bận (`LOAD ON`), Timer phần cứng được kích bởi bộ đếm độc lập của chip nên chu kỳ trung bình vẫn bám sát `100,003 ms` và không bị trôi tích lũy (nếu một nhịp `loop()` xử lý trễ tới `101,56 ms` thì nhịp kế tiếp thu ngắn còn `97,12 ms` để bù lại), trong khi cách cập nhật `lastMillisTick = now` bằng `millis()` bị kéo giãn lên `100,346 ms`/chu kỳ (còn ở Bài 2 dùng mốc tịnh tiến `nextDueMs += 2000` cho chu kỳ dài `2000 ms` nên giữ được `2000,00 ms`, nhưng độ phân giải vẫn phụ thuộc tốc độ quay của `loop()`).
- **Ba mức duty cycle PWM (`1 kHz`, 8 bit `0–255`):**
  - **`25%` (`PWM 25` → `duty=64`, `3769–6305 ms`):** Dải LED nhà kính và LED báo sáng dịu.
  - **`50%` (`PWM 50` → `duty=128`, `7540–10036 ms`):** Độ sáng tăng rõ rệt ở mức trung bình.
  - **`100%` (`PWM 100` → `duty=255`, `11287–13802 ms`):** Dải LED sáng mạnh tối đa; ngay sau lệnh `STOP` đều về `duty=0` (tắt hẳn). Video đối chiếu độ sáng: [TH03-house-pwm-led-d3.mp4](data/greenhouse/TH03-house-pwm-led-d3.mp4).

## 4.4 Kết quả ba ca thử bắt buộc

Tất cả 3 ca được thực hiện liên tục trên mô hình nhà kính trong phiên [TH03-house-full-20261128-120653-serial.log](data/greenhouse/TH03-house-full-20261128-120653-serial.log) với giới hạn chạy tối đa đặt là **`10000 ms` (`10 giây`)**:

| Ca | Đầu vào & kịch bản tạo | Kỳ vọng | Phản ứng thực tế trong log nhà kính | Kết luận |
|---|---|---|---|---|
| **Ca 1 – Bình thường** | Hệ đang `STOPPED`, cảm biến Uno `0x08` hợp lệ; gửi `PWM 50` → `START`, sau `2,5 s` gửi `STOP` | Chuyển sang `RUNNING` (`duty=128`), nhận `STOP` về `STOPPED` (`duty=0`) | `7540 ms`: `STOPPED->RUNNING reason=start`, `duty=128`; `10036 ms`: `RUNNING->STOPPED reason=stop`, `duty=0` | **Đạt** |
| **Ca 2 – Quá giới hạn thời gian** | Gửi `START` ở `duty=128` và để nguyên không gửi `STOP` quá `10 giây` | Tự động ngắt tải về `STOPPED` (`duty=0`) đúng mốc `10000 ms` | `15068 ms`: `STOPPED->RUNNING`, `duty=128` → đúng **`25068 ms`** (`+10000 ms`): tự chuyển `RUNNING->STOPPED reason=timeout`, `duty=0` | **Đạt** |
| **Ca 3 – Dữ liệu / lệnh lỗi khi đang CHẠY** | **(3a)** Đang `RUNNING`, gửi lệnh sai định dạng `BAD_CMD`<br>**(3b)** Đang `RUNNING`, kích hoạt lỗi đầu vào `FAULT ON` | Tắt tải ngay (`duty=0`), vào `FAULT`, chặn `START`; chỉ về `STOPPED` sau khi hết lỗi + `RESET` (không tự chạy lại) | **(3a)** `26832 ms` chạy → `28881 ms` nhận `BAD_CMD` → hạ ngay `duty=0`, `RUNNING->FAULT reason=input_invalid`; gửi `START` lúc `29716 ms` bị chặn (`start_rejected`); sau `FAULT OFF` + `RESET` (`30988 ms`) về `STOPPED`, `duty=0`.<br>**(3b)** `31809 ms` chạy → `33842 ms` `FAULT ON` → `duty=0`, `RUNNING->FAULT`; gửi `RESET` khi còn lỗi không thoát `FAULT`; sau `FAULT OFF` + `RESET` (`35945 ms`) về `STOPPED`, `duty=0`. | **Đạt** |

## 4.5 Đóng góp cá nhân

Các công việc em trực tiếp thực hiện:
- Đối chiếu sơ đồ mạch công suất mô hình nhà kính (`MOSFET 30N06` cho dải LED `J11/J13`, `MMBT3904` cho `LED_R`, và mạch cầu H kích mức thấp của bơm tại `GPIO15/17`), cấp nguồn 12 V và kiểm tra an toàn khởi động.
- Nạp firmware lên ESP32 (`COM3`), thực hiện bấm nút `BOOT` kiểm chứng chống dội 10 lần, quay video 3 mức sáng PWM và thu log đầy đủ 3 ca `DỪNG / CHẠY / LỖI` cùng phép đo Timer `100 ms`.

Công cụ AI (Codex / Antigravity) hỗ trợ tổ chức mã máy trạng thái dùng chung [`../common/fsm_safety.h`](../common/fsm_safety.h), viết script thu/phân tích thống kê Timer ([capture_serial.py](scripts/capture_serial.py), [analyze_timing.py](scripts/analyze_timing.py)) và biên tập báo cáo từ log thực nghiệm. Chi tiết tại [CONTRIBUTIONS.md](CONTRIBUTIONS.md).

### Lệnh biên dịch, nạp và chạy lại

```powershell
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -e greenhouse -e greenhouse-led
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -e greenhouse -t upload --upload-port COM3
..\TH2\.venv\Scripts\python.exe scripts\capture_serial.py --port COM3 --out data\greenhouse --interactive --quiet-timing
..\TH2\.venv\Scripts\python.exe scripts\analyze_timing.py data\greenhouse\TEN_TEP-events.csv --out-dir figures
```
