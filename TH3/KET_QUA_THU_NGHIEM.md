# TH03 - Bảng kết quả thử nghiệm cá nhân

Họ tên: **Đào Phương Linh** · MSSV: **23110186**

**Minh chứng kit cá nhân:** IN01/IN02 và TI01–TI03 bên dưới được thu trên kit. **Minh chứng nhà kính:** ca dừng chủ động, tự dừng, lỗi khi đang CHẠY và phép đo timer nằm ở [README, mục kết quả ba ca thử](README.md#44-kết-quả-ba-ca-thử-bắt-buộc). Lượt 16/11 dùng LED báo GPIO26 và lệnh Serial, lượt 28/11 dùng dải LED GPIO13 với nguồn 12 V và Uno hợp lệ. Có [video LED báo ở ba mức PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4), [log tải GPIO13](data/greenhouse/TH03-house-full-20261128-120653-serial.log) và log đếm nút BOOT ở mục 4. Chưa có lượt thử nút đồng thời với dữ liệu môi trường hợp lệ.

## 1. Cấu hình lượt thử

| Mục | Thông tin thực tế đã thực hiện |
|---|---|
| Ngày giờ thử | 16/11/2026 (nút BOOT & video PWM) và 28/11/2026 (full tải dải LED 12 V + Uno `0x08` + 3 ca FSM + Timer) |
| Kit thật hay mô phỏng | Mô hình nhà kính thật (`FARM_HOUSE`, nguồn ngoài 12 V) + đối chiếu kit ESP32 DevKit V1 |
| Board, chip và phiên bản framework | ESP32-D0WD-V3 (`esp32dev`), `espressif32@6.13.0` (Arduino-ESP32 2.0.17) |
| Phiên bản/commit mã nguồn | Nhánh `main` – `TH3/src/main.cpp` + `common/fsm_safety.h` |
| Cổng Serial, baud | `COM3`, `115200 baud` |
| GPIO và sơ đồ đấu dây | Dải LED `GPIO13/12` (`U11/U12 N531 -> MOSFET Q10/Q11 30N06`), `LED_R GPIO26` (`Q6 MMBT3904`), khóa tắt bơm `GPIO17=HIGH, GPIO15=LOW`, nút `BOOT GPIO0`, Uno I²C `0x08` (`SDA=33, SCL=32`) |
| Mức đầu ra an toàn | `duty = 0` (`LOW` cho MOSFET LED và `LED_R`, `HIGH` cho chân bơm kích mức thấp `GPIO17`) |
| Giới hạn chạy | `10000 ms` (`10 s`) cho cấu hình `greenhouse`; `5000 ms` (`5 s`) cho `greenhouse-led` |
| Clock/chia clock/chu kỳ timer | `APB 80000000 Hz / 80 = 1000000 Hz` (`1 tick = 1 µs`); ngưỡng `100000 tick = 100 ms`, tự nạp |
| Chống dội, giữ dài | Ngắt `FALLING` chỉ tăng biến `volatile`, chống dội phần mềm `35 ms` tại `loop()` |
| Cách tạo lỗi dữ liệu | Gửi lệnh sai định dạng (`BAD_CMD`) hoặc `FAULT ON` khi đang `RUNNING` (cộng giám sát Uno `0x08` quá `6000 ms`) |
| Giới hạn quan sát/đo | Quan sát độ sáng bằng mắt/video qua lồng kính; `loop_dt_us` đo thời điểm `loop()` xử lý tick |

## 2. Điều khiển, dừng và lỗi

| Mã | Đầu vào/thao tác | Kết quả mong đợi | Kết quả thực tế | Minh chứng |
|---|---|---|---|---|
| CT01 | Khởi động/nhấn EN | DỪNG, LED tắt, không tự chạy | `STATUS` báo `STOPPED`, `reason=boot`, `duty=0`, `sensor_valid=1` khi dùng nguồn 12 V và Uno (28/11) | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT02 | Dữ liệu hợp lệ, START | CHẠY ở duty đã chọn | `7540 ms`: `STOPPED->RUNNING`, `duty=128` tại GPIO13 | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT03 | Đang CHẠY, gửi STOP | Về DỪNG, LED tắt | `10036 ms`: `RUNNING->STOPPED reason=stop`, `duty=0`. Lệnh gửi qua Serial. Nút BOOT được thử riêng để đếm ngắt | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT04 | CHẠY, không nhấn dừng, chờ hết giới hạn | Tự về DỪNG, LED tắt; ghi thời gian thực tế | Bản LED báo tự dừng ở 5000 ms. Bản GPIO13 chạy từ `15068` đến `25068 ms`, đúng 10000 ms rồi PWM về 0 | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log), [CSV PWM 16/11](data/greenhouse/TH03-house-pwm-20261116-152559-002124-events.csv) |
| CT05 | Đang CHẠY, BAD_CMD hoặc FAULT ON | LỖI, LED tắt; ghi rõ lỗi giả lập | GPIO13 về `duty=0` tại `28881 ms` (lệnh sai) và `33842 ms` (lỗi giả lập), tiếp theo là `RUNNING->FAULT reason=input_invalid` | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT06 | FAULT vẫn ON, thử START và RESET | Không cho chạy/không xóa lỗi khi nguyên nhân còn tồn tại | `START` bị từ chối với `input_invalid` tại `29716 ms`. Log không có dòng riêng xác nhận thử RESET khi lỗi còn tồn tại | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT07 | FAULT OFF, chưa RESET; rồi RESET | Không tự chạy; sau xác nhận về DỪNG | `FAULT OFF` báo còn cần reset, rồi `RESET` đưa về `STOPPED` tại `30988` và `35945 ms`, `duty=0` | [Log phiên 28/11](data/greenhouse/TH03-house-full-20261128-120653-serial.log) |
| CT08 | Nhấn EN/RESET khi đang CHẠY | Sau boot LED tắt; không khôi phục CHẠY | Chưa thử | Chưa có |
| CT09 | Yêu cầu chạy đồng thời với dừng/lỗi | Đầu ra an toàn; ghi cách tạo tình huống | Chưa có lượt thử đồng thời trên nhà kính | Chưa có |
| CT10 | Đang CHẠY, yêu cầu cấu hình Wi-Fi | LED về an toàn trước khi mở cấu hình; START bị chặn trong lúc cấu hình | Chưa thử (phiên bản kit cũ) | Chưa có |

Ba ca theo đề là bình thường CT02/CT03, hết thời gian CT04 và lỗi CT05. Đều đạt theo log dải LED GPIO13 qua mạch công suất ngày 28/11/2026. Các ca CT08–CT10 chưa có minh chứng tương ứng.

## 3. PWM

| Mã | Duty yêu cầu | Cách thử | Kết quả mong đợi | Quan sát/đo thực tế | Minh chứng |
|---|---:|---|---|---|---|
| PW01 | 0% | PWM 0, START | LED tắt trong lần chạy logic | D3 tắt trên mô hình | [Video PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4), khoảng 00:03,5 |
| PW02 | 50% | PWM 50, START | LED có độ sáng trung gian so với 0/100% | D3 sáng đỏ | [Video PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4), khoảng 00:08,5 |
| PW03 | 100% | PWM 100, START | LED sáng ở mức đặt tối đa của thử nghiệm | D3 sáng rõ hơn lượt 50% | [Video PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4), khoảng 00:14,5 |

Cách quan sát: đối chiếu video sinh viên quay qua lồng kính với [CSV sự kiện PWM](data/greenhouse/TH03-house-pwm-20261116-152559-002124-events.csv). Cấu hình PWM của firmware là 1 kHz và 8 bit. Duty 0/128/255 tương ứng các mức đặt 0/50/100%. Đây là giá trị firmware đặt và quan sát hình ảnh. Chưa đo độ sáng hoặc dạng sóng bằng thiết bị.

Trên dải LED GPIO13 ngày 28/11, log ghi thêm PWM 25% (`duty=64`, `3769–6305 ms`), 50% (`duty=128`, `7540–10036 ms`) và 100% (`duty=255`, `11287–13802 ms`). Sau mỗi lượt STOP, duty trở về 0. [Log gốc](data/greenhouse/TH03-house-full-20261128-120653-serial.log).

## 4. Ngắt ngoài và chống dội

Lượt đếm trên nhà kính dùng nút BOOT (GPIO0), cạnh xuống và chống dội 35 ms. Chương trình tăng bộ đếm cạnh trong ISR, còn `loop()` xử lý chống dội và ghi sự kiện. Hai mốc `boot_status` ở `63 ms` và `40135 ms` thuộc cùng phiên `f5c5a900-1`; có 10 dòng `boot_button` giữa hai mốc. Các lần đọc DHT11 trong lượt chỉ dùng USB đều lỗi.

Trên firmware nhà kính, ISR gắn BOOT GPIO0, cạnh `FALLING`, chỉ tăng `rawButtonEdges`. `loop()` kiểm tra mức ổn định 35 ms, tăng `debouncedPresses` và ghi log. GPIO27 là nút START trong lượt kit cũ.

Ghi bộ đếm đầu/cuối phiên; số tăng thêm bằng cuối trừ đầu. Với cạnh CHANGE, một lần nhấn/nhả có thể tạo nhiều cạnh; không ép số cạnh bằng số lần nhấn vật lý.

| Mã | Tác vụ khác | Nút thử | Số nhấn vật lý đã đếm | Ngắt thô đầu/cuối/tăng | Nhấn hợp lệ đầu/cuối/tăng | Nhận xét thực tế | Minh chứng |
|---|---|---|---|---|---|---|---|
| IN01 | LOAD OFF (`load=0` ở hai mốc) | CHẠY, GPIO27 | Lượt yêu cầu 10 lần; sinh viên cung cấp log sau khi thử | 11 / 23 / **+12** | 5 / 15 / **+10** | Có 12 cạnh thô và 10 nhấn hợp lệ; số cạnh thô dư 2 so với số nhấn được chấp nhận | [Hai dòng STATUS sinh viên cung cấp](data/TH03-IN01-LOAD-OFF-status.log) |
| IN02 | LOAD ON (`load=1` ở hai mốc) | CHẠY, GPIO27 | Lượt yêu cầu 10 lần; sinh viên cung cấp log sau khi thử | 23 / 39 / **+16** | 15 / 25 / **+10** | Có 16 cạnh thô và 10 nhấn hợp lệ trong lượt có tác vụ phụ; số cạnh thô dư 6 so với số nhấn được chấp nhận | [Hai dòng STATUS sinh viên cung cấp](data/TH03-IN02-LOAD-ON-status.log) |
| IN-NK | Thử nút trên nhà kính chỉ dùng USB | BOOT, GPIO0 | 10 | 0 / 13 / **+13** | 0 / 10 / **+10** | Ghi đủ 10 nhấn sau chống dội. DHT11 báo lỗi trong lượt này | [CSV sự kiện](data/greenhouse/TH03-house-boot-usb-20261116-161618-970635-events.csv) · [Log Serial](data/greenhouse/TH03-house-boot-usb-20261116-161618-970635-serial.log) |
| IN03 | Giữ GPIO27 ≥ ngưỡng cấu hình rồi nhả | CHẠY/Wi-Fi | Chưa thử | Chưa thử | Chưa thử | Chưa kiểm tra việc phát START ngoài ý muốn | Chưa có |

IN01 lấy hai mốc `t_ms=722254` và `841250`; IN02 lấy `1002658` và `1072384` từ log được cung cấp trong chat. Đây là các bản chụp bộ đếm, không phải bản ghi Serial liên tục. Hai lượt cùng ghi nhận 10 nhấn hợp lệ; IN02 là phép thử với tác vụ phụ có giới hạn khoảng 3000 microsecond mỗi vòng theo mã hiện tại. Kết quả phù hợp với tác dụng chống dội. Chưa có dạng sóng để xác định nguyên nhân từng cạnh dư, thời gian dội hoặc độ trễ xử lý; không kết luận LOAD ON gây ra số cạnh dư lớn hơn chỉ từ một cặp lượt. Cần xác nhận số lần nhấn vật lý thực tế nếu khác 10 lần theo hướng dẫn; không dùng bộ đếm đã lọc để tự suy ra số nhấn vật lý.

Chưa có phép đo dạng sóng tiếp điểm hoặc thời gian dội bằng thiết bị đo.

## 5. Timer phần cứng và so sánh millis()

Phép đo mặc định dựa trên thời điểm **loop xử lý tick**, không đo trực tiếp thời điểm ISR. Ghi số tick chờ khi các sự kiện bị dồn. ISR chỉ tăng bộ đếm; log/in số liệu nằm ngoài ISR.

| Mã | Cách lập lịch | Chu kỳ cấu hình | Tác vụ khác | Số khoảng giữ lại | Khoảng xử lý min/trung bình/max (ms) | Số tick chờ lớn nhất | Nguồn dữ liệu |
|---|---|---|---|---|---|---|---|
| TI01 | Timer phần cứng TH3 | 100 ms | LOAD OFF | 869 | 99.994 / 100.000008 / 100.005 | 1 | [Phân tích log](figures/TH03-20261101-221302-070107-timing-summary.md) |
| TI02 | Timer phần cứng TH3 | 100 ms | LOAD ON: tác vụ phụ khoảng 3000 microsecond/vòng; không có sự kiện nút trong log này | 1267 | 97.056 / 100.000639 / 101.228 | 1 | [Log sự kiện](data/TH03-20261101-221302-070107-events.csv) |
| TI03a | Kiểm millis() trong TH3 | 100 ms | LOAD OFF | 869 | 99.996 / 100.000002 / 100.004 | Không có bộ đếm tick ngắt | [Phân tích log](figures/TH03-20261101-221302-070107-timing-summary.md) |
| TI03b | Kiểm millis() trong TH3 | 100 ms | LOAD ON: tác vụ phụ khoảng 3000 microsecond/vòng | 1266 | 100.069 / 100.079274 / 101.250 | Không có bộ đếm tick ngắt | [Phân tích log](figures/TH03-20261101-221302-070107-timing-summary.md) |
| TI04 | millis() TH2 | 3000 ms | Đọc DHT11, ADC, LCD và kiểm nút theo chương trình TH2 | 39 khoảng của 40 mẫu | 3000 / 3000 / 3000 (timestamp phân giải ms) | Không áp dụng | [CSV TH2](../TH2/data/TH02-millis-d6716f6e-1-20261027-132835-455331-samples.csv) |

Nguồn TI01-TI03 là [tệp log thực tế đã thu](data/TH03-20261101-221302-070107-serial.log). Tệp có hai lần khởi động; phân tích dùng phiên cuối, từ LOAD OFF đầu tiên tại 4406 ms đến EOF 218888 ms. Có chín đoạn LOAD; loại dòng timer và millis đầu mỗi đoạn vì khoảng đo có thể bắt đầu trước khi đổi điều kiện. Timer có 2145 dòng trong vùng chọn, giữ 2136 khoảng; millis giữ 2135 khoảng. Tất cả dòng timer trong vùng chọn có pending=1, không có tick dồn pending>1. [JSON phương pháp và thống kê](figures/TH03-20261101-221302-070107-timing-summary.json).

Nhận xét: trung bình khoảng xử lý timer gần 100 ms ở cả hai điều kiện. Khi LOAD ON, khoảng xử lý tại loop biến thiên rộng hơn; một tick được xử lý trễ có thể làm khoảng đến lần xử lý kế tiếp ngắn lại. Không diễn giải min 97.056 ms thành chu kỳ phần cứng bị đổi. Cách kiểm millis() hiện dùng mốc thời điểm xử lý làm mốc mới nên khoảng xử lý trung bình có tải là khoảng 100.079 ms trong lượt này.

Lượt log timer không ghi nhận sự kiện button/state, vì vậy không dùng tệp này làm bằng chứng đã thao tác nút khi đo timer. Minh chứng nút với tải nằm riêng ở IN02.

Giới hạn so sánh: đây là thời điểm loop xử lý, không phải timestamp ISR hay phép đo dạng sóng. TH2 và TH3 khác chu kỳ, công việc và độ phân giải timestamp (TH2 theo ms; log khoảng xử lý TH3 theo microsecond). Dữ liệu TH2 min/mean/max 3000 ms không chứng minh không có sai lệch dưới 1 ms. Không suy rộng thành bảo đảm thời gian thực trong mọi tác vụ.

Lượt nhà kính ngày 28/11 ghi thêm kết quả trong cùng điều kiện LOAD OFF/ON. Timer phần cứng có trung bình `100.000000 ms` (151 khoảng) và `100.002642 ms` (151 khoảng). Với `millis()`, trung bình lần lượt `100.000013 ms` (151 khoảng) và `100.346133 ms` (150 khoảng). Số tick dồn lớn nhất là 1. [Bảng thống kê nhà kính](figures/TH03-house-full-20261128-120653-timing-summary.md).

## 6. Cấu hình Wi-Fi bằng nút

Phiên bản kit cũ có ca WF00, xác minh AP mở và được máy tính phát hiện trong lượt ngày 01/11. Chưa thực hiện đủ quy trình xác thực, lưu và phục hồi cấu hình. Firmware TH3 trên nhà kính hiện tại không triển khai chức năng này.

| Mã | Ca thử | Thao tác | Kết quả mong đợi | Kết quả thực tế và thời gian | Đầu ra thực tế | Minh chứng đã che thông tin |
|---|---|---|---|---|---|---|
| WF00 | Khả năng mở AP | Mở giao diện cấu hình và quét Wi-Fi | Máy tính phát hiện AP của firmware | Đã phát hiện AP | Chưa đo đầu ra | [Tóm tắt đã che thông tin](data/TH03-WF00-AP-visibility-20261101-223328-summary.json) |
| WF01 | Mạng đúng | Giữ nút mở cấu hình; nhập thông tin đúng | Kết nối thành công, lưu cấu hình; vẫn DỪNG | Chưa thử | Chưa thử | Chưa có |
| WF02 | Mật khẩu sai | Mở lại cấu hình; nhập mật khẩu sai | Kết nối hết giới hạn/không thành công; có đường cấu hình lại; START bị chặn | Chưa thử | Chưa thử | Chưa có |
| WF03 | Khởi động lại | Sau WF01, nhấn EN/RESET | Đọc cấu hình đã lưu, thử kết nối có giới hạn; không tự chạy | Chưa thử | Chưa thử | Chưa có |
| WF04 | Vào lại cấu hình | Giữ nút khi đã có cấu hình | Mở lại giao diện; đầu ra an toàn; nhả nút không tạo START | Chưa thử | Chưa thử | Chưa có |
| WF05 | Thoát/hết thời gian cấu hình | STOP/WIFI CANCEL hoặc chờ 120 giây | Thoát có kiểm soát, đầu ra an toàn; không tự xóa khóa do thất bại | Chưa thử | Chưa thử | Chưa có |
| WF06 | Chủ động trở về offline | WIFI FORGET | Xóa cấu hình/khóa thất bại; về DỪNG; chỉ chạy sau START mới | Chưa thử | Chưa thử | Chưa có |

WF01–WF06 là ca thử bổ sung của phiên bản có cấu hình Wi-Fi. Đề TH03 hiện hành không yêu cầu phần này.

## 7. Tổng hợp

- Trên mô hình đã kiểm tra FSM qua Serial, phân tích timer, quan sát ba mức PWM của LED báo D3 và ghi log điều khiển dải LED GPIO13. `FAULT ON` là lệnh tạo lỗi giả lập trên ESP32 thật.
- Trên nhà kính, 10 lần nhấn BOOT cho 13 cạnh thô và 10 lần nhấn sau chống dội. Chưa có lượt nhấn khi dữ liệu cảm biến hợp lệ.
- [Mã nguồn](src/main.cpp), [sơ đồ trạng thái](figures/fsm_diagram.png), [log nhà kính](data/greenhouse/) và [video PWM](data/greenhouse/TH03-house-pwm-led-d3.mp4).
