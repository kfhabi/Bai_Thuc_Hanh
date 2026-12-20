# Hồ sơ mở rộng cá nhân (Mục 5.2 — TH10)

Họ tên: **Đào Phương Linh** · MSSV: **23110186**

## Hướng mở rộng lựa chọn: Điều khiển tự động và lập lịch tưới tại biên

Xem [hồ sơ thiết kế, kiểm thử và giới hạn](EDGE_SCHEDULING.md) và [chuẩn bị Raspberry Pi](../SETUP_PI.md). Phần mềm lập lịch tích hợp vào TH10, giữ nguyên firmware. Phần thử nghiệm AIoT trước đây được lưu dưới đây để đối chiếu.

## Demo AIoT trên Dashboard TH10

1. Khởi động lại Hub TH10, tải lại Dashboard, chọn `node01` và chờ hai mẫu hợp lệ liên tiếp. Phần AIoT không yêu cầu đổi firmware hay cài thêm thư viện.
2. Hàng **AIoT · Nhiệt độ** hiển thị dự báo EWMA và độ lệch. Chấm đỏ trên biểu đồ đánh dấu cảnh báo. Isolation Forest là kết quả đối chiếu. Cả hai chỉ đọc dữ liệu, không thay đổi `RuleEngine`.
3. Bấm **Mô phỏng +6,5 °C**. Máy chủ chạy ba mẫu trong RAM gồm nhiệt độ nền, một xung và nhiệt độ nền. Nền lấy từ mẫu mới của trạm hoặc dùng 27 °C nếu thiếu mẫu phù hợp. Kết quả mô phỏng tách khỏi biểu đồ, SQLite, CSV và MQTT.
4. Chọn 15, 30 hoặc 60 phút rồi bấm **Xuất CSV** phía trên biểu đồ. Dùng `device_id`, `boot_id`, `seq` để đối chiếu từng mẫu. Giờ nhận trong CSV là UTC. Bấm **Sao lưu ngay** bằng tài khoản quản trị để giữ toàn bộ phiên.

### Cách đọc kết quả

- EWMA dùng α = 0,3. Mẫu vượt dải 0–60 °C hoặc lệch quá 1,2 °C bị đánh dấu. Không cập nhật mốc theo một xung đơn. Ba mẫu lệch liên tiếp gần nhau tạo mốc mới. Khi đổi phiên, số thứ tự không tăng hoặc gián đoạn trên 30 giây, hệ thống lấy lại mốc.
- Isolation Forest dùng 64 cây trên phân bố độ lệch của `node01` ngày 28 và 30/11. Điểm từ 0,75 được đánh dấu nghi vấn. Điểm này không phải xác suất hỏng cảm biến.
- Chạy `TH5\.venv\Scripts\python.exe TH10\extension\evaluate_dashboard.py` từ `Code_thuc_hanh` để đánh giá ngày 01/12. Với bản sao lưu, thêm `--db <đường-dẫn-bản-sao.db> --date 2026-12-18`. Chỉ các xung thêm vào bản sao trong RAM có nhãn. Không suy ra độ chính xác thực địa từ kết quả mô phỏng.

## Thử nghiệm ngoại tuyến ban đầu trên 111 mẫu

Phần bên dưới mô tả phiên bản thử nghiệm trước khi tích hợp. Dải 0–60 °C dùng để so sánh trong AIoT. Bộ thu TH5 hiện kiểm tra nhiệt độ từ −40 đến 100 °C.

### 1. Hướng lựa chọn và vấn đề cần giải quyết

- **Hướng chọn:** **AIoT — Dự báo vi khí hậu ngắn hạn kết hợp Cổng lọc bất thường phần dư (EWMA Residual Gate) trước bộ luật điều khiển tự động.**
- **Vấn đề thực tế trên mô hình nhà kính:**
  1. Ở `TH5`, tầng kiểm định `validate_payload()` chỉ loại bỏ giá trị nằm ngoài dải vật lý cứng (`temp ∈ [0, 60] °C`, `hum ∈ [0, 100] %`). Nếu trên đường dây DHT11 / I²C xuất hiện một xung nhiễu đơn mẫu làm nhiệt độ nhảy vọt giả tạo từ `27,0 °C` lên `33,5 °C` (vẫn nằm trong `[0, 60] °C`), bản tin vẫn được gắn `temp_valid = 1` và kích hoạt nhầm lệnh `START` của luật tự động `TH7` (`≥ 32,0 °C`).
  2. Câu hỏi nghiên cứu: *(a)* Trên chuỗi thời gian thực thu từ nhà kính, bộ dự báo làm mượt mũ `EWMA` (chọn tham số trên tập huấn luyện theo thời gian) so với phương án cơ sở `Persistence` ($\hat{y}_{t+1} = y_t$) đạt sai số `MAE / RMSE` như thế nào? *(b)* Cổng kiểm tra phần dư $|\,y_t - \hat{y}_{t|t-1}\,| > \tau$ học từ tập huấn luyện có chặn được xung nhiễu nằm trong dải `[0, 60] °C` mà không gây báo động giả trên dữ liệu thật hay không?

### 2. Phần kế thừa từ TH01–TH09 và phần tự mở rộng

- **Phần kế thừa:**
  - Cơ sở dữ liệu chuỗi thời gian SQLite WAL đa node (`node01`, `node02`) thu thật trên mô hình nhà kính qua kênh MQTT TLS `8883` (`TH5`, `TH8`, `TH9`).
  - Quy tắc kiểm dải tĩnh `[0, 60] °C` (`TH5/th5_common.py`) và ngưỡng kích hoạt tự động `32,0 °C / 29,5 °C` (`TH7/rule/rule_engine.py`).
- **Phần tự mở rộng trong `TH10/extension/`:**
  - Trích xuất bộ dữ liệu chuẩn hóa có dấu thời gian thực `UTC+07:00` từ SQLite sang [greenhouse_dataset.csv](greenhouse_dataset.csv) (`111` mẫu hợp lệ từ `node01` và `node02` đo ngày `28/11/2026`).
  - Xây dựng script đánh giá tái lập hoàn toàn [evaluate_aiot.py](evaluate_aiot.py) và xuất biên bản định lượng [results.json](results.json): chia tập **Train (70% đầu theo thời gian)** và **Test (30% cuối theo thời gian)** nghiêm ngặt không xáo trộn ngẫu nhiên; tối ưu hệ số $\alpha$ hoàn toàn trên `Train` và chỉ báo cáo kết quả trên `Test`.

### 3. Giải pháp dự kiến và phương án cơ sở (Baseline)

| Bài toán | Phương án cơ sở (Baseline) | Phương án đề xuất (AIoT nhẹ cho biên / Hub) |
| --- | --- | --- |
| Dự báo bước kế tiếp $\hat{y}_{t+1}$ | **Persistence:** $\hat{y}_{t+1} = y_t$ (giữ nguyên giá trị đo ngay trước đó) | **EWMA một bước trước:** $\ell_t = \alpha y_t + (1-\alpha)\ell_{t-1}$, $\hat{y}_{t+1} = \ell_t$ với $\alpha \in \{0.05,\dots,0.95\}$ chọn theo `RMSE` nhỏ nhất trên tập `Train` |
| Phát hiện đột biến trong dải | **Kiểm dải tĩnh TH5:** báo lỗi khi $y_t \notin [0, 60]\,^\circ\text{C}$ | **Cổng phần dư EWMA (Residual Gate):** học ngưỡng $\tau = \max(\mu_{\text{res,train}} + 3\sigma_{\text{res,train}},\, 1.2\,^\circ\text{C})$ trên tập `Train`; gắn cờ bất thường khi $|\,y_t - \ell_{t-1}\,| > \tau$ trước khi đưa vào `RuleEngine` |

### 4. Minh chứng khả thi ban đầu

- **Tệp nguồn & dữ liệu:** [evaluate_aiot.py](evaluate_aiot.py) · [greenhouse_dataset.csv](greenhouse_dataset.csv) · [results.json](results.json) *(chạy lại bằng `python TH10/extension/evaluate_aiot.py`)*.
- **Điều kiện đo thực tế:** Mô hình nhà kính vật lý đặt trong phòng thí nghiệm điều hòa ổn định (`27,0 – 28,0 °C`, `45 – 47 %RH`), chu kỳ lấy mẫu `3 giây`, cảm biến DHT11 đọc qua Arduino Uno I²C `0x08`.

### Bảng 4.1 — Kết quả dự báo 1 bước trên tập kiểm tra độc lập theo thời gian (`Test` 30% cuối — dữ liệu đo thật 100%)

| Chuỗi đo (Node) | Cửa sổ `Train` (70% đầu) | Cửa sổ `Test` (30% cuối) | $\alpha$ chọn trên `Train` | Baseline Persistence (`MAE` / `RMSE`) | EWMA đề xuất (`MAE` / `RMSE`) | Nhận xét trung thực từ số liệu |
| --- | --- | --- | :---: | :---: | :---: | --- |
| Nhiệt độ `node01` (`°C`) | `33` mẫu (`12:38` → `13:40`) | `15` mẫu (`13:40` → `14:26`) | `0.95` | **`0.0467 °C`** / **`0.1571 °C`** | `0.0491 °C` / `0.1572 °C` | **Chưa vượt Baseline** trên chuỗi phòng máy đẳng nhiệt (bước lượng tử `0.1 °C`, gần như hằng số từng đoạn nên $\hat{y}_{t+1}=y_t$ đã tiệm cận tối ưu). |
| Độ ẩm `node01` (`%RH`) | `33` mẫu | `15` mẫu | `0.95` | `0.0000 %` / `0.0000 %` | `0.0000 %` / `0.0000 %` | Độ ẩm tập `Test` giữ phẳng ở `45 %RH`, hai phương pháp cho sai số `0`. |
| Độ ẩm `node02` (`%RH`) | `44` mẫu (`14:29` → `14:36`) | `19` mẫu (`14:36` → `14:42`) | `0.55` | **`0.0526 %`** / **`0.2294 %`** | `0.0870 %` / `0.2558 %` | Dao động nguyên `45 ↔ 46 %RH` không có xu hướng nên làm mượt tạo trễ nhẹ so với Persistence. |

### Bảng 4.2 — Kết quả phát hiện xung bất thường (tách bạch số đo thật và ca tiêm nhiễu mô phỏng)

| Tập kiểm tra | Nguồn dữ liệu | Kiểm dải tĩnh `[0, 60] °C` (Baseline TH5) | Cổng phần dư EWMA ($\tau = 1.2\,^\circ\text{C}$) | Ý nghĩa vận hành |
| --- | --- | :---: | :---: | --- |
| **Tập `Test` đo thật (`15` mẫu `node01`)** | **100% số đo phần cứng thật** | `0 / 15` báo động giả (`0%`) | **`0 / 15` báo động giả (`0%`)** | Không gây khóa nhầm khi nhiệt độ thực ổn định hoặc nhích nhẹ `0.1 °C`. |
| **Ca tiêm xung nhiễu đơn mẫu (`3` xung: `+5.5`, `+6.5`, `+8.0 °C` → `32.5..35.0 °C`)** | **Mô phỏng tách riêng trên nền mẫu thật** | Phát hiện `0 / 3` (`0%`) — *để lọt sang luật TH7* | **Phát hiện `3 / 3` (`100%`)** | Chặn đứng xung nhiễu đơn mẫu nằm trong dải `[0, 60] °C` trước khi kích bật tải giả. |

### 5. Giới hạn hiện tại và kế hoạch phát triển thành khóa luận

- **Giới hạn hiện tại:**
  1. Tập dữ liệu đo thật hiện mới gồm `111` mẫu trong điều kiện phòng máy điều hòa ít biến thiên nhiệt, nên mô hình dự báo xu hướng chưa thể hiện lợi thế trước `Persistence` — cần thu thập chuỗi dài nhiều ngày đêm có chu kỳ bức xạ mặt trời thật và lúc bật đèn sưởi/quạt tải công suất.
  2. Phần đánh giá bắt xung trong dải (`+5.5..+8.0 °C`) đang dùng **ca tiêm nhiễu mô phỏng tách riêng** vì trong phiên đo ngắn tại phòng lab chưa xuất hiện xung EMI tự nhiên vượt `32 °C`.
  3. Độ phân giải cảm biến DHT11 hạn chế (`±2 °C`, độ trễ nhiệt lớn).
- **Kế hoạch tiếp theo (hướng khóa luận):**
  1. Nâng cấp cảm biến chính lên `SHT31` I²C (`±0.2 °C`), thu thập liên tục `7–14 ngày` gồm cả trạng thái bật/tắt cơ cấu chấp hành (`ledR / quạt / bơm`) làm biến ngoại sinh (`exogenous input`).
  2. Huấn luyện mô hình dự báo đa bước (`ARX / Ridge / TinyML 1D-CNN` lượng tử hóa `int8`) dự báo trước `5–10 phút` để điều khiển đón đầu (Model Predictive / Pre-cooling) thay vì chỉ đợi vượt ngưỡng tĩnh `32 °C`, đồng thời tích hợp trực tiếp cổng phần dư vào `TH10/services/hub_server.py`.
