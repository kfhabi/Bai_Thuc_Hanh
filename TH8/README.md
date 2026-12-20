# Bài 8 — Phân quyền và bảo vệ kết nối

Họ tên: **Đào Phương Linh** · MSSV: **23110186** · Nhóm: **Bài cá nhân**

## File trong repo này

- [rbac_matrix.md](rbac_matrix.md) — bảng ma trận vai–hành động trên HTTPS API, quyền đọc/ghi theo topic trên MQTT Broker, mối đe dọa và ranh giới tin cậy.
- [broker/mosquitto.conf](broker/mosquitto.conf) & [broker/acl.conf](broker/acl.conf) — cấu hình Mosquitto TLS cổng `8883` (`tls_version tlsv1.2`, `allow_anonymous false`, múi giờ `UTC+07:00`) và tách quyền đọc/ghi từng topic cho 4 tài khoản, đã loại bỏ hoàn toàn bí mật.
- [README_tls.md](README_tls.md) & [broker/provision.py](broker/provision.py) — hướng dẫn và công cụ sinh CA riêng, chứng chỉ máy chủ gắn `Subject Alternative Name (SAN)` và băm mật khẩu cho 4 tài khoản MQTT (khóa riêng và tệp mật khẩu nằm trong `broker/private/` đã đưa vào [`.gitignore`](.gitignore)).
- [access_api.py](access_api.py) — máy chủ HTTPS (TLS 1.2+, cổng `8443`) kiểm quyền RBAC 2 vai (`operator` / `admin`) bằng `SHA-256` + `hmac.compare_digest` và ghi nhật ký kiểm toán JSONL.
- [firmware/src/main.cpp](firmware/src/main.cpp) — firmware ESP32 `node01` trên mô hình nhà kính bật `-DTH6_MQTT_TLS` (`WiFiClientSecure` + `setCACert(MQTT_CA_CERT)` + đồng bộ giờ NTP `time.google.com`).
- [log_allowed.txt](log_allowed.txt) & [log_denied.txt](log_denied.txt) — nhật ký thực nghiệm các ca hợp lệ và các ca bị từ chối trên mô hình nhà kính thật + Docker Mosquitto TLS + HTTPS API.
- [access_log.txt](access_log.txt) & [access_commands_log.txt](access_commands_log.txt) — bản trích xuất nhật ký kiểm toán `access.jsonl` và vòng lệnh–ACK qua kênh TLS.

## 5.1 Ma trận quyền

Chi tiết đầy đủ được trình bày tại [rbac_matrix.md](rbac_matrix.md). Tóm tắt hai lớp kiểm quyền đã áp dụng ở phía máy chủ và broker (không chỉ ẩn nút giao diện):

### Quyền trên HTTPS API (`access_api.py` — cổng `8443`)

| Hành động / Endpoint | Chưa xác thực / Sai token | Vận hành (`operator`) | Quản trị (`admin`) |
| --- | :---: | :---: | :---: |
| Xem số đo, lịch sử, trạng thái (`GET /api/telemetry`, `/api/history`, `/api/state`) | `401 Unauthorized` | `200 OK` | `200 OK` |
| Gửi lệnh `START / STOP / RESET` & tra cứu ACK (`POST/GET /api/commands`) | `401 Unauthorized` | `202 Accepted` / `200 OK` | `202 Accepted` / `200 OK` |
| Đổi chế độ Tự động / Thủ công (`PUT/POST /api/mode`) | `401 Unauthorized` | **`403 Forbidden`** | `200 OK` |
| Đổi ngưỡng nhiệt độ luật tự động (`POST /api/thresholds`) | `401 Unauthorized` | **`403 Forbidden`** | `200 OK` |

### Quyền theo Topic trên MQTT Broker (`broker/acl.conf` — cổng `8883`)

| Tài khoản MQTT | Được phép `write` (Publish) | Được phép `read` (Subscribe) | Ca bị chặn đã kiểm chứng thực tế ([log_denied.txt](log_denied.txt)) |
| --- | --- | --- | --- |
| `node01` | `sv23110186/node01/telemetry`, `.../node01/ack` | `sv23110186/node01/cmd` | `Denied PUBLISH` khi cố tự phát lệnh vào `sv23110186/node01/cmd` hoặc ghi sang `sv23110186/node02/telemetry` (`delivered=0`) |
| `node02` | `sv23110186/node02/telemetry`, `.../node02/status` | *(Không có quyền đọc)* | `Denied PUBLISH` khi cố phát lệnh điều khiển vào `sv23110186/node01/cmd` (`delivered=0`) |
| `ingest-service` | *(Không có quyền ghi)* | `sv23110186/+/telemetry` (`node01`, `node02`) | `Denied PUBLISH` khi cố phát lệnh vào `sv23110186/node01/cmd` (`delivered=0`) |
| `control-service` | `sv23110186/node01/cmd` | `sv23110186/node01/telemetry`, `.../ack`, `.../node02/status` | Chỉ gửi lệnh và đọc trạng thái/ACK, không có quyền ghi giả mạo `telemetry` |

**Nhận diện mối đe dọa và ranh giới tin cậy:** Trên mạng Wi-Fi dùng chung tại phòng thí nghiệm (`172.16.48.0/20`), kẻ tấn công có thể nghe lén lưu lượng MQTT không mã hóa để lấy mật khẩu hoặc dùng một node cảm biến phụ (`node02`) bị chiếm quyền để publish `{"cmd":"START"}` vào `sv23110186/node01/cmd` làm bật cơ cấu chấp hành trái phép. Hệ thống đặt 3 ranh giới bảo vệ độc lập: (1) đường truyền Wi-Fi → Broker bắt buộc qua TLS `8883` có kiểm chứng chỉ CA và SAN; (2) `acl.conf` tại Broker chặn mọi gói `PUBLISH .../cmd` từ `node01`, `node02` và `ingest-service` (đã xác nhận `Denied PUBLISH` trong log Mosquitto); (3) tầng ứng dụng HTTPS `8443` chặn `401`/`403` và ghi kiểm toán vào [access_log.txt](access_log.txt) không làm lộ Bearer token.

## 5.2 Xác minh TLS

- **Vì sao chỉ bật cổng `8883` chưa đủ chứng minh kết nối đã được bảo vệ đúng?** Nếu ESP32 gọi `setInsecure()` hoặc client Python tắt kiểm tra chứng chỉ/hostname (`CERT_NONE`, `tls_insecure_set(True)`), kết nối vẫn đi qua cổng `8883` nhưng chấp nhận bất kỳ chứng chỉ tự ký giả mạo nào — kẻ tấn công đứng giữa (Man-in-the-Middle) vẫn giải mã và đọc/sửa toàn bộ gói tin hoặc mật khẩu MQTT.
- **Cách xác minh thực tế và kết quả ([log_allowed.txt](log_allowed.txt), [log_denied.txt](log_denied.txt)):**
  1. **Cấu hình SAN cho cả PC và ESP32:** Khi kiểm thử thật trên mô hình nhà kính, lần nạp đầu tiên chỉ đặt `IP:172.16.51.0` trong SAN khiến thư viện `mbedTLS 2.x` của Arduino-ESP32 từ chối bắt tay (`ssl/tls alert bad certificate`) vì `mbedTLS 2.x` đối chiếu chuỗi địa chỉ máy chủ với trường `dNSName`. Đã cập nhật [broker/provision.py](broker/provision.py) ghi cả `IP:172.16.51.0,DNS:172.16.51.0` vào SAN và đồng bộ giờ thực qua `time.google.com` trước khi gọi `transport.setCACert(MQTT_CA_CERT)`.
  2. **Ca hợp lệ (đúng CA + đúng IP/SAN `172.16.51.0`):** ESP32 `node01` trên mô hình nhà kính kết nối TLS `8883` thành công, gửi số đo thật (`temp=27.0..27.1°C`, `hum=45%`, `rssi=-56 dBm`), nhận lệnh `START` (`cmd_id=17f49ca0-...` → `confirmed`, `state=RUNNING`) và `STOP` (`cmd_id=83f3f41c-...` → `confirmed`, `state=STOPPED`); client kiểm thử xác nhận `TLSv1.3` (`TLS_AES_256_GCM_SHA384`).
  3. **Ca sai tên máy chủ (`server_hostname=wrong.invalid`, dùng đúng `ca.crt`):** bị từ chối ngay ở bước bắt tay TLS với lỗi `CERTIFICATE_VERIFY_FAILED: Hostname mismatch, certificate is not valid for 'wrong.invalid'`.
  4. **Ca sai CA (`Untrusted_Rogue_CA`):** bị từ chối bắt tay với lỗi `CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate`, đồng thời Mosquitto ghi `tlsv1 alert unknown ca`.

## 5.3 Đóng góp cá nhân

Bài thực hành cá nhân do em (**Đào Phương Linh — 23110186**) trực tiếp thực hiện toàn bộ trên mô hình nhà kính vật lý và máy tính cá nhân:
- Xây dựng và hiệu chỉnh [broker/provision.py](broker/provision.py) sinh CA riêng + chứng chỉ SAN tương thích cả OpenSSL/Python lẫn `mbedTLS` trên ESP32, cấu hình [broker/mosquitto.conf](broker/mosquitto.conf) và [broker/acl.conf](broker/acl.conf) tách biệt 4 danh tính MQTT, kiểm tra [`.gitignore`](.gitignore) không để lộ khóa riêng hay mật khẩu.
- Cấu hình và nạp firmware TLS cho ESP32 nhà kính ([firmware/src/main.cpp](firmware/src/main.cpp)), xử lý đồng bộ giờ NTP (`time.google.com`) trong mạng phòng lab để kiểm hạn chứng chỉ thật.
- Thực thi trọn bộ ca kiểm thử hợp lệ và sai quyền (TLS đúng/sai CA/sai hostname, sai mật khẩu MQTT, 4 ca vi phạm Topic ACL, HTTPS RBAC `401`/`403`/`200`/`202` giữa `operator` và `admin`), thu thập minh chứng gốc tại [log_allowed.txt](log_allowed.txt), [log_denied.txt](log_denied.txt), [access_log.txt](access_log.txt) và biên soạn [rbac_matrix.md](rbac_matrix.md), [README_tls.md](README_tls.md).
