# Hướng dẫn tạo và xác minh chứng chỉ TLS / Tài khoản Broker (TH8)

> **Nguyên tắc bảo mật:** Repo **không lưu** khóa riêng tư (`*.key`), tệp băm mật khẩu (`broker/private/passwords`), token API hay `secrets.h`. Các đường dẫn nhạy cảm đã được chặn trong [`.gitignore`](.gitignore) (`broker/private/`, `firmware/include/secrets.h`, `*.key`, `*.pem`, `.env`). Người chấm hoặc thành viên tái lập môi trường chỉ cần chạy đúng một lệnh dưới đây để sinh bộ chứng chỉ và tài khoản mới.

## 1. Tạo CA riêng, chứng chỉ máy chủ có SAN và 4 tài khoản MQTT

Từ thư mục `TH8/`, chạy script [`broker/provision.py`](broker/provision.py) kèm địa chỉ IP hoặc tên miền thực tế mà ESP32 và dịch vụ trên PC dùng để kết nối:

```powershell
python broker/provision.py 172.16.51.0 127.0.0.1 localhost
```

Script tự động thực hiện:
1. Sinh khóa CA thử nghiệm (`RSA 3072-bit`, `CA:TRUE,pathlen:0`) và xuất chứng chỉ công khai `broker/private/ca.crt` (khóa riêng `ca.key` chỉ tồn tại trong thư mục tạm lúc ký rồi bị xóa ngay).
2. Sinh khóa riêng `broker/private/server.key` (`RSA 2048-bit`) và ký chứng chỉ máy chủ `broker/private/server.crt` với trường mở rộng bắt buộc:
   - `subjectAltName = IP:172.16.51.0,DNS:172.16.51.0,IP:127.0.0.1,DNS:127.0.0.1,DNS:localhost` *(ghi đồng thời `IP:` cho OpenSSL/Python và `DNS:` cho mbedTLS 2.x trên Arduino-ESP32 kiểm khớp tên máy chủ)*
   - `basicConstraints = critical,CA:FALSE`
   - `extendedKeyUsage = serverAuth`
3. Gọi container `eclipse-mosquitto:2` (`mosquitto_passwd`) để tạo mật khẩu băm riêng biệt cho 4 danh tính trong `broker/private/passwords`:
   - `node01`
   - `node02`
   - `ingest-service`
   - `control-service`

*(Có thể truyền mật khẩu qua biến môi trường `TH8_PW_NODE01`, `TH8_PW_NODE02`, `TH8_PW_INGEST_SERVICE`, `TH8_PW_CONTROL_SERVICE` khi chạy tự động, hoặc nhập trực tiếp từ bàn phím khi chạy thủ công).*

## 2. Khởi chạy Mosquitto TLS Broker cổng `8883`

```powershell
docker compose up -d
```

Container đọc `broker/private/` ở chế độ chỉ đọc (`:ro`), sao chép sang `tmpfs` `/run/th8` với `umask 077` và lắng nghe duy nhất trên cổng TLS `8883` (`tls_version tlsv1.2`, `allow_anonymous false`, `TZ=Asia/Ho_Chi_Minh`).

## 3. Cấu hình chứng chỉ công khai `ca.crt` cho ESP32 và dịch vụ Python

1. **Trên ESP32 (`TH8/firmware` và `TH9/firmware`):**
   - Sao chép `firmware/include/secrets.example.h` thành `firmware/include/secrets.h` (đã nằm trong `.gitignore`).
   - Điền `WIFI_SSID`, `WIFI_PASSWORD`, `MQTT_HOST` khớp với IP trong `SAN`, tài khoản `node01` (hoặc `node02` cho `TH9`), và dán nội dung công khai của `broker/private/ca.crt` vào hằng chuỗi `MQTT_CA_CERT`.
   - Firmware gọi `configTime(0, 0, "pool.ntp.org")` để lấy giờ thực kiểm tra hạn chứng chỉ và gọi `transport.setCACert(MQTT_CA_CERT)` (tuyệt đối **không** dùng `setInsecure()`).
2. **Trên dịch vụ thu nhận (`TH5/ingest_service.py`) và API phân quyền (`TH8/access_api.py`):**
   - Truyền `--port 8883 --mqtt-ca ../TH8/broker/private/ca.crt` để `paho-mqtt` kiểm tra chuỗi tin cậy CA và đối chiếu khớp IP/hostname trong `SAN` của broker.

## 4. Kiểm chứng từ chối chứng chỉ sai / sai tên máy chủ

- **Hợp lệ (đúng CA + đúng IP trong SAN):** kết nối TLS hoàn tất (`TLSv1.2` / `TLSv1.3`), xác minh chuỗi chứng chỉ thành công.
- **Sai CA (dùng CA khác không ký `server.crt`):** bắt tay TLS bị chặn ngay lập tức với lỗi `CERTIFICATE_VERIFY_FAILED (self-signed certificate in certificate chain / unable to get local issuer certificate)`.
- **Sai tên máy chủ (kết nối cùng cổng `8883`, tin đúng `ca.crt`, nhưng kiểm chứng với hostname `wrong.invalid` không nằm trong SAN):** bắt tay TLS bị từ chối với lỗi `CERTIFICATE_VERIFY_FAILED (Hostname mismatch, certificate is not valid for 'wrong.invalid')`.
