# Firmware cầu nối Arduino Uno (`uno_dht`)

Project PlatformIO độc lập cho Arduino Uno trên mô hình nhà kính:
- Đọc cảm biến **DHT11** ở chân `D8` mỗi 2 giây (`PIN_DHT`, có thể ghi đè qua `build_flags` nếu thử trên chân khác).
- Đóng vai trò **I²C Slave tại địa chỉ `0x08`** (`A4 = SDA`, `A5 = SCL`), trả 4 byte Big-Endian gồm `nhiệt độ × 10` (`int16`) và `độ ẩm × 10` (`int16`), báo lỗi bằng `0x7FFF`.
- Nạp cố định 1 lần cho Uno; các bài `TH2` → `TH10` trên ESP32 đọc qua `common/uno_i2c.h`.

## Biên dịch và nạp

```powershell
pio run -d uno_dht
pio run -d uno_dht -t upload --upload-port COM_UNO
```
