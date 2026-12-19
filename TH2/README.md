# Bài 2 – Đọc và kiểm tra cảm biến

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân theo thông báo của giảng viên**

Chương trình chạy trực tiếp trên **mô hình nhà kính** (`FARM_HOUSE`): Arduino Uno R3 đọc cảm biến **DHT11** tại chân `D8` ([`../uno_dht/`](../uno_dht/README.md)) và cung cấp khung 4 byte Big-Endian qua I²C Slave `0x08` cho **ESP32** (`SDA = GPIO33`, `SCL = GPIO32`), đồng thời ESP32 đọc biến trở `RV1` qua **ADC `GPIO39`**, hiển thị **LCD 16×2 (`0x27`)**, lọc trung bình trượt **MA5** và so sánh lập lịch `millis()` với `delay(2000)`. Các bộ CSV đối chiếu trước đó trên bộ đo rời cũng được giữ nguyên trong `data/` để so sánh khi nhiệt độ biến thiên mạnh và khi rút/cắm lại dây cảm biến.

## File trong repo này

- [src/main.cpp](src/main.cpp) – khóa tắt máy bơm an toàn khi khởi động (`GPIO17 = HIGH`, `GPIO15 = LOW`), quét I²C, đọc DHT11 qua Uno (`0x08`), đọc biến trở ADC (`GPIO39`), xử lý nút `BOOT` (`GPIO0`) / lệnh phản hồi Serial `? -> #PONG`, hiển thị LCD `0x27` và xuất CSV kèm MA5.
- [include/th2_core.h](include/th2_core.h) – bộ lọc `MovingAverage5` (chỉ đưa mẫu hợp lệ vào cửa sổ 5 mẫu) và chống dội nút `DebouncedButton`.
- [include/uno_dht_i2c.h](include/uno_dht_i2c.h) – liên kết tới [`../common/uno_i2c.h`](../common/uno_i2c.h) (firmware Uno nằm tại [`../uno_dht/`](../uno_dht/)).
- [platformio.ini](platformio.ini) – hai cấu hình dùng chung một mã nguồn, chỉ khác duy nhất cách chờ giữa hai kỳ đọc: `millis` (mặc định, không chặn) và `delay` (`-DTH2_USE_DELAY`, gọi `delay(2000)` chặn vòng lặp).
- [scripts/capture_serial.py](scripts/capture_serial.py), [scripts/analyze_csv.py](scripts/analyze_csv.py), [scripts/requirements.txt](scripts/requirements.txt) – công cụ thu Serial, đo độ trễ phản hồi `? -> #PONG`, kiểm chứng MA5 và vẽ biểu đồ.
- [CONTRIBUTIONS.md](CONTRIBUTIONS.md) – đóng góp cá nhân và phần được hỗ trợ.

| Lượt đo thực tế | Môi trường | Số mẫu | Tệp dữ liệu minh chứng |
|---|---|---|---|
| **Nhà kính – `millis()` (`b9d00e05-1`)** | Mô hình nhà kính (`Uno 0x08`, `2000 ms`) | 35 hợp lệ + 10 probe | [CSV mẫu](data/greenhouse/TH02-millis-b9d00e05-1-20261128-114105-835679-samples.csv), [CSV sự kiện](data/greenhouse/TH02-millis-b9d00e05-1-20261128-114105-835679-events.csv), [CSV độ trễ `?`](data/greenhouse/TH02-millis-b9d00e05-1-20261128-114105-835679-probes.csv), [log gốc](data/greenhouse/TH02-20261128-114105-835679-serial.log) |
| **Nhà kính – `delay()` (`1d5e3c90-1`)** | Mô hình nhà kính (`Uno 0x08`, `2000 ms`) | 35 hợp lệ + 10 probe | [CSV mẫu](data/greenhouse/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples.csv), [CSV sự kiện](data/greenhouse/TH02-delay-1d5e3c90-1-20261128-120153-770740-events.csv), [CSV độ trễ `?`](data/greenhouse/TH02-delay-1d5e3c90-1-20261128-120153-770740-probes.csv), [log gốc](data/greenhouse/TH02-20261128-120153-770740-serial.log) |
| Đối chiếu biến thiên – `millis` (`d6716f6e-1`) | Bộ đo rời (`DHT11`, `3000 ms`) | 40 hợp lệ | [CSV mẫu](data/TH02-millis-d6716f6e-1-20261027-132835-455331-samples.csv), [CSV sự kiện](data/TH02-millis-d6716f6e-1-20261027-132835-455331-events.csv), [log gốc](data/TH02-20261027-132835-455331-serial.log) |
| Đối chiếu biến thiên – `delay` (`3ba6d063-1`) | Bộ đo rời (`DHT11`, `3000 ms`) | 40 hợp lệ | [CSV mẫu](data/TH02-delay-3ba6d063-1-20261027-133849-438750-samples.csv), [CSV sự kiện](data/TH02-delay-3ba6d063-1-20261027-133849-438750-events.csv), [log gốc](data/TH02-20261027-133849-438750-serial.log) |
| **Thử lỗi & tự phục hồi (`5aae8f44-1`)** | Ngắt/nối lại dây DATA cảm biến | 22 hợp lệ, 8 lỗi | [CSV mẫu](data/TH02-delay-5aae8f44-1-20261027-140229-928148-samples.csv), [CSV sự kiện](data/TH02-delay-5aae8f44-1-20261027-140229-928148-events.csv), [log gốc](data/TH02-20261027-140229-928148-serial.log) |

## 4.1 Cấu hình (setup)

Trên **mô hình nhà kính** (nguồn ngoài 12 V cấp cho mạch công suất, Uno `COM4` chạy `uno_dht`, ESP32 `COM3` chạy `TH2` ở `115200 baud`), chu kỳ lấy mẫu được đặt là **`2000 ms`** (2 giây/mẫu, thu 35 mẫu liên tục trong ~70 giây). Lý do chọn `2000 ms`: theo datasheet của **DHT11**, thời gian tối thiểu giữa hai lần đọc liên tiếp là **1 giây (`1000 ms`)**; chọn `2000 ms` tạo biên an toàn gấp đôi để cảm biến ổn định nhiệt – ẩm và khớp với chu kỳ cập nhật của Arduino Uno trên mô hình.

### Bảng chân thực tế trên mô hình nhà kính (đối chiếu sơ đồ `farm_house_schematic_rev1.0.1.pdf`)

| Thành phần | Kết nối phần cứng | Thư viện / Cấu hình |
|---|---|---|
| **DHT11 (`J19`)** | Chân `DATA_RH2` → **Arduino Uno `D8`** (`+5V`, `GND`, điện trở kéo lên `R6 = 3,3 kΩ`) | `Adafruit DHT sensor library 1.4.7` trên Uno |
| **Cầu I²C Uno ↔ ESP32** | Uno `A4 (SDA) / A5 (SCL)` ↔ **ESP32 `GPIO33 (SDA) / GPIO32 (SCL)`** (`R24/R25 = 3,3 kΩ` lên `+5V`) | `Wire` `100 kHz`, địa chỉ Slave **`0x08`**, timeout `50 ms` |
| **LCD 16×2 (`J8`)** | Dùng chung bus I²C **`GPIO33 (SDA) / GPIO32 (SCL)`**, nguồn `+5V` | `duinoWitchery/hd44780 1.3.2`, địa chỉ **`0x27`** |
| **Biến trở `RV1` (`POT`)** | Chân giữa `ADC_IN` → **ESP32 `GPIO39` (`SENSOR_VN`)**, hai đầu nối `+3V3` và `GNDD` | `ADC1` 12 bit (`0–4095`), suy hao `ADC_11db` |
| **Nút nhấn trên bo** | **ESP32 `GPIO0` (`BOOT`)**, nhấn kéo `LOW` | `INPUT_PULLUP`, chống dội phần mềm `35 ms` |
| **Khóa an toàn máy bơm** | **ESP32 `GPIO17 = HIGH`, `GPIO15 = LOW`** ngay đầu `setup()` | Ngăn mạch cầu H kích mức thấp tự bật bơm khi cấp 12 V |

### Kết quả quét I²C và quy đổi ADC thực tế

Log khởi động trích nguyên văn từ lượt đo nhà kính [TH02-20261128-114105-835679-serial.log](data/greenhouse/TH02-20261128-114105-835679-serial.log) xác nhận phát hiện đồng thời cả Arduino Uno (`0x08`) và LCD 16×2 (`0x27`) trên `SDA=33, SCL=32`:

```text
#EVENT,b9d00e05,b9d00e05-1,millis,1,57,"session","TH02 greenhouse; Uno=0x08; ADC=GPIO39; mode=millis"
#I2C,0x08,ACK
#I2C,0x27,ACK
#EVENT,b9d00e05,b9d00e05-1,millis,2,86,"i2c_scan","SDA=33 SCL=32 addresses=0x08 0x27"
#READY,TH02,millis,period_ms=2000,max_samples=300
```

- **Quy đổi ADC (`GPIO39`):** Mã thô 12 bit `adc_raw` (`0–4095`) được quy đổi sang phần trăm toàn thang `adc_percent = adc_raw * 100.0 / 4095.0` và điện áp hiệu chuẩn `adc_mv = analogReadMilliVolts(39)`. Trên mô hình nhà kính (biến trở `RV1` đặt cố định bên trong lồng kính), `adc_raw` ghi nhận `3376–3600` (`82,44–87,91%`, `2909–2924 mV`). Trong lượt xoay kiểm tra dải đo trên biến trở rời ([CSV `3ba6d063-1`](data/TH02-delay-3ba6d063-1-20261027-133849-438750-samples.csv)), mã ADC thay đổi từ `563` (`13,75%`, `612 mV`) qua `1857` (`45,35%`, `1684 mV`) đến `3413` (`83,35%`, `2849 mV`); vùng hai đầu gần `0 V` và `3,3 V` của ADC ESP32 có tính phi tuyến và bão hòa sớm quanh `~3,1 V` ở mức suy hao `ADC_11db`.

### Lệnh biên dịch, nạp và phân tích

```powershell
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -e millis -e delay
C:\Users\Dell\.platformio\penv\Scripts\platformio.exe run -e millis -t upload --upload-port COM3
.\.venv\Scripts\python.exe scripts\capture_serial.py --port COM3 --reset --out-dir data\greenhouse --samples 35 --probe-count 10
.\.venv\Scripts\python.exe scripts\analyze_csv.py data\greenhouse\TEN_TEP-samples.csv --period-ms 2000 --out-dir figures
```

## 4.2 Cách báo lỗi

Khi cảm biến mất kết nối hoặc Uno báo lỗi (`0x7FFF` → `sensor_error`, hoặc mất phản hồi I²C `0x08` → `no_response`), chương trình **giữ nguyên dòng CSV và timestamp `t_ms`**, đặt cờ `valid=0`, ghi mã lỗi vào cột `error`, và **để trống hoàn toàn 4 cột `temp_c`, `rh_pct`, `temp_ma5`, `rh_ma5`** (tuyệt đối không gán `0` để không nhầm với nhiệt độ `0 °C`). Biến trở ADC vẫn đọc độc lập, màn hình LCD báo `DHT11 ERR: ...`.

1. **Dòng log lỗi thật trên mô hình nhà kính** (khi Uno `0x08` chưa phản hồi I²C, chỉ có `0x27` trả lời ACK):
   ```text
   #EVENT,65ad9de9,65ad9de9-1,millis,3,3232,"sensor_error","seq=1 no_response"
   65ad9de9,65ad9de9-1,millis,1,2224,0,,,0,no_response,3344,81.66,2862,,,1008
   ```
2. **Dòng log lỗi thật khi ngắt/nối lại dây `DATA` của DHT11** (mẫu 11 trong [CSV thử lỗi `5aae8f44-1`](data/TH02-delay-5aae8f44-1-20261027-140229-928148-samples.csv) và [Serial log gốc](data/TH02-20261027-140229-928148-serial.log)):
   ```text
   5aae8f44,5aae8f44-1,delay,11,33675,3046,,,0,dht_read_failed,3408,83.22,2846,,,60
   #EVENT,5aae8f44,5aae8f44-1,delay,4,33735,"sensor_error","seq=11 dht_read_failed"
   ```
   Trong phiên `5aae8f44-1` (30 mẫu liên tiếp), mẫu `1–10` đọc bình thường (`valid=1`), mẫu `11–18` báo lỗi khi ngắt dây (`valid=0`, cột số đo trống), và mẫu `19–30` tự động phục hồi (`valid=1`) ngay sau khi cắm lại dây mà không cần khởi động lại vi điều khiển.

## 4.3 Bộ lọc đã chọn

Em chọn bộ lọc **trung bình trượt 5 mẫu hợp lệ (`MovingAverage5` – MA5, kích thước cửa sổ `N = 5`)** cài đặt trong [include/th2_core.h](include/th2_core.h). Bốn mẫu hợp lệ đầu tiên chưa đủ 5 mẫu nên để trống MA5; từ mẫu hợp lệ thứ 5 trở đi, `MA5` bằng trung bình cộng của 5 mẫu hợp lệ gần nhất. Các mẫu lỗi (`valid=0`) không được đưa vào cửa sổ nên không làm sai lệch đường lọc.

| Lượt đo | Biểu đồ nhiệt độ (Gốc vs MA5) | Biểu đồ độ ẩm (Gốc vs MA5) | JSON kiểm chứng MA5 (`mismatches = 0`) |
|---|---|---|---|
| **Nhà kính – `delay` (`1d5e3c90-1`)** | [Nhiệt độ nhà kính `delay`](figures/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples-temperature.png) | [Độ ẩm nhà kính `delay`](figures/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples-humidity.png) | [JSON thống kê](figures/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples-summary.json) |
| **Nhà kính – `millis` (`b9d00e05-1`)** | [Nhiệt độ nhà kính `millis`](figures/TH02-millis-b9d00e05-1-20261128-114105-835679-samples-temperature.png) | [Độ ẩm nhà kính `millis`](figures/TH02-millis-b9d00e05-1-20261128-114105-835679-samples-humidity.png) | [JSON thống kê](figures/TH02-millis-b9d00e05-1-20261128-114105-835679-samples-summary.json) |
| **Biến thiên nhiệt – `millis` (`d6716f6e-1`)** | [Nhiệt độ biến thiên](figures/TH02-millis-d6716f6e-1-20261027-132835-455331-samples-temperature.png) | [Độ ẩm biến thiên](figures/TH02-millis-d6716f6e-1-20261027-132835-455331-samples-humidity.png) | [JSON thống kê](figures/TH02-millis-d6716f6e-1-20261027-132835-455331-samples-summary.json) |

**Trên mô hình nhà kính ở điều kiện ổn định (`1d5e3c90-1`, trong lồng kính kín):**

![Nhiệt độ gốc và MA5 trên mô hình nhà kính](figures/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples-temperature.png)

**Đối chiếu thêm khi nhiệt độ môi trường biến thiên nhanh (`d6716f6e-1`):**

![Nhiệt độ gốc và MA5 khi có biến thiên nhanh](figures/TH02-millis-d6716f6e-1-20261027-132835-455331-samples-temperature.png)

![Độ ẩm gốc và MA5 khi có biến thiên nhanh](figures/TH02-millis-d6716f6e-1-20261027-132835-455331-samples-humidity.png)

- **Nhận xét về độ mượt:** Trên mô hình nhà kính (`1d5e3c90-1`), tín hiệu nhiệt độ gốc nhảy bậc lượng tử qua lại giữa `27,80 °C` và `27,90 °C` với độ biến thiên trung bình giữa hai mẫu liên tiếp `mean(|x[k]-x[k-1]|) = 0,0567 °C/mẫu`; sau lọc MA5 đường tín hiệu mượt hẳn (`27,82–27,88 °C`), độ biến thiên giảm còn `0,0080 °C/mẫu` (**giảm `85,9%`**). Ở lượt biến thiên rộng (`d6716f6e-1` và `3ba6d063-1`), dao động từng bước giảm `18,9%–58,1%` cho nhiệt độ và `30,5%–63,1%` cho độ ẩm.
- **Nhận xét về độ trễ và hạn chế:** Vì MA5 lấy trung bình mẫu hiện tại với 4 mẫu trước đó, tuổi trung bình của cửa sổ trễ khoảng **2 chu kỳ lấy mẫu** (`4 giây` ở chu kỳ `2000 ms`, `6 giây` ở chu kỳ `3000 ms`). Trong lượt `d6716f6e-1`, nhiệt độ gốc chạm đáy `20,10 °C` tại mẫu 8 nhưng đường MA5 chạm đáy `20,52 °C` tại mẫu 10 (trễ **2 mẫu = 6 giây** và biên độ đỉnh/đáy bị san phẳng bớt).

## 4.4 Kết quả thí nghiệm lập lịch (`delay` vs `millis`)

Hai bản `delay` và `millis` chạy trực tiếp trên cùng mô hình nhà kính với chu kỳ đặt **`2000 ms`**, mỗi bản thu **35 mẫu** kèm **10 phép thử phản hồi** (máy tính tự động gửi ký tự `'?'` qua Serial lúc `+250 ms` sau khi nhận mẫu – đúng lúc vi điều khiển đang chờ kỳ đọc kế tiếp – và đo thời gian tới khi nhận `#PONG`):

| Tiêu chí so sánh | Bản A – Chờ chặn `delay(2000)` (`1d5e3c90-1`) | Bản B – Mốc thời gian `millis()` (`b9d00e05-1`) |
|---|---|---|
| Tệp minh chứng trên nhà kính | [CSV mẫu `delay`](data/greenhouse/TH02-delay-1d5e3c90-1-20261128-120153-770740-samples.csv) · [CSV probe `delay`](data/greenhouse/TH02-delay-1d5e3c90-1-20261128-120153-770740-probes.csv) | [CSV mẫu `millis`](data/greenhouse/TH02-millis-b9d00e05-1-20261128-114105-835679-samples.csv) · [CSV probe `millis`](data/greenhouse/TH02-millis-b9d00e05-1-20261128-114105-835679-probes.csv) |
| Số mẫu hợp lệ / lỗi | `35 / 0` (đủ 35 mẫu liên tiếp) | `35 / 0` (đủ 35 mẫu liên tiếp) |
| Chu kỳ đặt | `2000 ms` | `2000 ms` |
| Chu kỳ thực tế `min / mean / max` | **`2020 / 2020,94 / 2021 ms`** | **`2000 / 2000,00 / 2000 ms`** |
| **Độ lệch chu kỳ so với `2000 ms`** | **Trễ `+20` đến `+21 ms` mỗi mẫu** (trôi tích lũy `+712 ms` sau 35 mẫu) | **`0 ms`** trên toàn bộ 34 khoảng cách mẫu |
| **Độ trễ phản hồi lệnh `? -> #PONG` trong lúc chờ** | **`1750 – 1797 ms` (trung bình `1771,6 ms`)** – phải đứng chờ hết `delay(2000)` | **`< 1 ms` (`0,0 ms` trên đồng hồ host, 10/10 lần)** – phản hồi tức thì |
| Thử nhấn nút vật lý đổi trang LCD (lượt đối chiếu) | Không nhận được lần nhấn nào trong lúc đang ngủ `delay()` | Nhận đủ `6/6` lần nhấn, đổi trang LCD ngay |

**Kết luận:** Bản **`millis()`** phản hồi nút nhấn/lệnh Serial gần như tức thì (`< 1 ms`) và giữ đúng chu kỳ `2000 ms` (`0 ms` sai lệch) vì bù được thời gian đọc I²C + ghi LCD (`~21 ms`). Ngược lại, bản **`delay(2000)`** cộng dồn thời gian thực thi tác vụ làm chu kỳ thực tế bị kéo dài thành `~2021 ms` (hoặc `3046 ms` ở lượt đọc trực tiếp DHT11) và làm "đơ" hoàn toàn việc kiểm tra nút/Serial suốt gần 2 giây chờ.

## 4.5 Đóng góp cá nhân

Các công việc em trực tiếp thực hiện trên phần cứng:
- Kiểm tra sơ đồ mạch mô hình nhà kính, cấp nguồn 12 V, nạp firmware đọc DHT11 qua I²C `0x08` cho Arduino Uno (`COM4`) và nạp hai bản `millis` / `delay` cho ESP32 (`COM3`).
- Phát hiện và xử lý hiện tượng máy bơm kích mức thấp (`GPIO17`) tự chạy khi khởi động, kiểm tra hiển thị LCD `0x27`, đọc biến trở `GPIO39` và thu đủ hai bộ CSV 35 mẫu + 10 phép đo độ trễ trên mô hình nhà kính.
- Thực hiện thêm các lượt thử xoay biến trở và ngắt/cắm lại dây cảm biến trên bộ đo rời để có minh chứng lỗi/phục hồi liên tục.

Công cụ AI (Codex / Antigravity) hỗ trợ cấu trúc lại mã nguồn C++ gọn nhẹ, viết script thu/phân tích CSV (`capture_serial.py`, `analyze_csv.py`), xuất đồ thị `matplotlib` và tổng hợp báo cáo theo số liệu đo thực tế. Chi tiết ghi tại [CONTRIBUTIONS.md](CONTRIBUTIONS.md).
