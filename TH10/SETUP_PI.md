# Chuẩn bị TH10 chạy độc lập trên Raspberry Pi

Raspberry Pi chạy Broker MQTT TLS, bộ thu và Hub HTTPS (cùng bộ lập lịch tưới). ESP32 giữ firmware hiện tại và thực hiện FSM an toàn như trước. Laptop/điện thoại chỉ cần kết nối LAN để mở dashboard. Lịch, dữ liệu và nhật ký nằm trên Pi; laptop có thể tắt mà không làm dừng các dịch vụ trên Pi.

## 1. Chuẩn bị trước khi mượn Pi

- Kiểm thử phần mềm trên Windows, tiếp tục sử dụng `TH10/scripts/start_system.ps1` hoặc `TH10/scripts/verify_e2e.py`.
- Chuẩn bị Raspberry Pi OS 64-bit, Python 3.11+, Docker Engine và Docker Compose v2 tương thích ARM64. Kiểm tra bằng `python3 --version`, `docker info`, `docker compose version`. Cài trước nếu Pi chưa có môi trường; không tính thời gian cài OS vào thời gian demo nhà kính.
- Chuyển các thư mục `TH5` đến `TH10` cần cho dịch vụ sang Pi, giữ cấu trúc tương đối của repo. Tạo môi trường Python mới ở Pi; bỏ `.venv`, `.pio`, `graphify-out`, log và dữ liệu thử cũ khi sao chép mã nguồn. Chỉ chuyển các tệp cấu hình TLS cần thiết theo bước sau.
- Xác định `MQTT_HOST`, cổng 8883 và mạng Wi-Fi mà ESP32 đã được nạp. Pi phải tiếp quản đúng IP/DNS này và dùng cấu hình TLS đã được firmware tin cậy. Không cho Pi và laptop sử dụng cùng một IP đồng thời. Nếu laptop đang phát hotspot, chuẩn bị điểm truy cập độc lập với laptop để thử nghiệm tắt laptop được; ESP32 phải truy cập được điểm truy cập bằng cấu hình Wi-Fi hiện có.
- Chuyển riêng **qua kênh nội bộ an toàn** bốn tệp hiện dùng `TH10/broker/private/ca.crt`, `server.crt`, `server.key`, `passwords` lên Pi. Bảo mật thư mục bằng quyền truy cập của tài khoản chạy ứng dụng. Không chạy `provision.py` để tạo CA mới cho Pi vì firmware hiện chứa CA cũ. Chứng chỉ phải còn hạn, có tên/IP khớp Broker và dashboard HTTPS. Cơ chế provisioning hiện tại chỉ lưu CA công khai, nên cần xác nhận bộ chứng chỉ còn hiệu lực trước khi mượn.
- Bảo đảm đồng hồ Pi và ESP32 chính xác khi kiểm thử. ESP32 vẫn cần đồng bộ NTP để kiểm tra TLS khi khởi động. Khi Pi mất nguồn hoặc khởi động trong lúc không có nguồn thời gian, không coi việc chạy đúng lịch là đã được bảo đảm. Nếu dùng Pi mượn, ưu tiên thẻ SD do mình quản lý và không để lại mật khẩu, khóa hoặc dữ liệu cá nhân sau buổi demo.

## 2. Khởi chạy trực tiếp trên Pi

Từ thư mục gốc repo trên Pi:

```bash
python3 -m venv TH10/.venv
TH10/.venv/bin/python -m pip install -r TH10/requirements.txt
docker compose -f TH10/docker-compose.yml pull

sudo timedatectl set-timezone Asia/Ho_Chi_Minh
sudo timedatectl set-ntp true
timedatectl status

TH10/.venv/bin/python TH10/scripts/start_edge.py --broker-host IP_HOAC_DNS_DA_NAP --bind 0.0.0.0
```

Thay `IP_HOAC_DNS_DA_NAP` bằng địa chỉ mà firmware đang sử dụng. Script sẽ yêu cầu mật khẩu MQTT của `ingest-service` và `control-service` cùng token Operator/Admin khác nhau (tối thiểu 24 ký tự), nếu chưa được cung cấp trong môi trường. Nếu chưa có `TH10/data/accounts.db`, nhập thêm mật khẩu Web cho `admin` và `operator` (10–128 ký tự). Script giữ nguyên MQTT TLS, ACL và phân quyền HTTPS. Chỉ dùng `--insecure-http` khi thử trên loopback của máy tính.

Mở `https://IP_HOAC_DNS_DA_NAP:8443/` từ laptop hoặc điện thoại trong LAN. Trình duyệt phải tin cậy CA nội bộ hiện dùng. Khi kết thúc thử nghiệm, Ctrl+C đóng Hub và bộ thu, Broker Docker vẫn có thể thu nhận kết nối. Có thể dừng riêng Broker khi không cần nữa bằng `docker compose -f TH10/docker-compose.yml stop`.

### Triển khai khi không có Internet

Bộ cài cá nhân được chuẩn bị ở ngoài repo vì có chứng chỉ riêng và thông tin xác thực. Các tệp tải sẵn gồm wheel Python (`paho-mqtt` và `pip`), image `eclipse-mosquitto:2` cho `linux/arm64` ở dạng Docker tar, và bộ Docker Engine/Compose ARM64 nếu Pi chưa cài. Mã nguồn script cài Docker ngoại tuyến được lưu tại [scripts/install_docker_offline.sh](scripts/install_docker_offline.sh) và [scripts/docker-offline.service](scripts/docker-offline.service).

Khi cần cài Engine, chạy từ gốc repo, trỏ đối số vào thư mục chứa các binary đã xác minh checksum:

```bash
bash TH10/scripts/install_docker_offline.sh /duong/dan/Bo_cai_Pi_TH10/docker-offline
```

Script dùng Docker Engine static 29.10.2, Compose 5.8.1, `SHA256SUMS` và các gói `deps/bookworm/` hoặc `deps/trixie/` nếu thiếu iptables. Nguồn chính thức: [Docker Engine ARM64](https://download.docker.com/linux/static/stable/aarch64/), [Docker Compose 5.8.1](https://github.com/docker/compose/releases/tag/v5.8.1), [Debian Bookworm/Trixie](https://packages.debian.org/). Cần Linux ARM64 64-bit, systemd, cgroups, quyền sudo và các công cụ mạng phù hợp. Nếu script bổ sung quyền nhóm Docker, đăng nhập lại theo thông báo trước khi tiếp tục.

Ví dụ khi đã chép wheel và image tar sang thư mục ngoài repo; thay các đường dẫn, host cho đúng môi trường:

```bash
WHEELS=/duong/dan/wheels
python3 -m venv --without-pip TH10/.venv
PYTHONPATH="$WHEELS/pip-25.3-py3-none-any.whl" TH10/.venv/bin/python -m pip install --no-index --find-links "$WHEELS" pip==25.3 -r TH10/requirements.txt
docker image load -i /duong/dan/images/mosquitto-arm64.tar
docker image inspect --format '{{.Os}}/{{.Architecture}}' eclipse-mosquitto:2
docker compose -f TH10/docker-compose.yml up -d --pull never
TH10/.venv/bin/python TH10/scripts/start_edge.py --skip-broker --broker-host IP_HOAC_DNS_DA_NAP --bind 0.0.0.0
```

Kiểm tra SHA-256 các tệp tải sẵn trước khi cài/nạp; image phải là `linux/arm64`. Nếu dùng systemd ở mục 3, thêm `ExecStartPre=/usr/bin/docker compose -f /home/pi/Code_thuc_hanh/TH10/docker-compose.yml up -d --pull never` (đường dẫn Docker có thể là `/usr/local/bin/docker` với bản static) và thêm `--skip-broker` vào `ExecStart` để giữ chế độ ngoại tuyến sau khi khởi động lại. Sử dụng socket Docker cục bộ của Pi. Script kiểm thử được xác minh trên Windows/Docker giả lập ARM64; cần nghiệm thu trên Pi thật.

## 3. Tự khởi chạy sau khi Pi khởi động lại (systemd)

Để chứng minh lịch được phục hồi khi Pi khởi động lại, có thể chạy cùng script dưới systemd. Ví dụ dưới đây giả định repo tại `/home/pi/Code_thuc_hanh` và tài khoản `pi` đã có quyền chạy Docker. Thay đường dẫn và tài khoản theo Pi thực tế.

Tạo `/home/pi/.config/th10-edge.env` với quyền `600`. Điền các giá trị thật qua trình soạn thảo, không đưa tệp vào repo hoặc nhật ký:

```ini
TH10_INGEST_PASSWORD=...
TH10_CONTROL_PASSWORD=...
TH10_OPERATOR_TOKEN=...
TH10_ADMIN_TOKEN=...
TH10_ADMIN_PASSWORD=...
TH10_OPERATOR_PASSWORD=...
```

Hai mật khẩu Web dùng để khởi tạo cơ sở dữ liệu tài khoản trong lần chạy đầu tiên. Cơ sở dữ liệu này cần được lưu giữ khi chuyển máy để duy trì các tài khoản đã tạo.

Tạo `/etc/systemd/system/th10-edge.service`, thay địa chỉ MQTT đã nạp:

```ini
[Unit]
Description=TH10 Greenhouse Edge
Wants=network-online.target time-sync.target
After=network-online.target time-sync.target docker.service
Requires=docker.service

[Service]
User=pi
WorkingDirectory=/home/pi/Code_thuc_hanh
EnvironmentFile=/home/pi/.config/th10-edge.env
ExecStart=/home/pi/Code_thuc_hanh/TH10/.venv/bin/python /home/pi/Code_thuc_hanh/TH10/scripts/start_edge.py --broker-host IP_HOAC_DNS_DA_NAP --bind 0.0.0.0
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Sau đó, bật dịch vụ và kiểm tra trạng thái:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now th10-edge.service
systemctl status th10-edge.service
journalctl -u th10-edge.service -n 50 --no-pager
```

Chỉ chạy một Hub và một bộ thu cho cùng hệ nhà kính. Không khởi chạy script trực tiếp trong khi systemd đang quản lý dịch vụ.

## 4. Kịch bản cần xác minh với Pi thật

1. Kiểm tra ESP32 kết nối đúng Broker trên Pi, dashboard nhận bản tin mới và lệnh thủ công vẫn có ACK.
2. Tạo một lịch trong thời gian gần, bật chế độ theo lịch, tắt laptop nhưng giữ Pi và mạng nội bộ hoạt động. Đối chiếu thời điểm lệnh START/ACK, trạng thái bơm và thời điểm dừng.
3. Tạo lịch ở thời điểm sau khi Pi dự kiến khởi động lại. Xác nhận lịch vẫn tồn tại, hệ thống thực hiện đúng khi tới giờ. Xem nhật ký để kiểm tra không gửi lại cùng một lần chạy sau khi restart.
4. Kiểm tra điều kiện từ chối lịch khi dữ liệu đã cũ hoặc mưa (ưu tiên minh chứng từ thao tác thực tế an toàn, có thể thử phần mềm trước).
5. Trích xuất nhật ký `TH10/logs/`, sao lưu SQLite qua dashboard và quay video demo. Ghi riêng các kết quả thử trên Windows và trên Pi. Khi kết thúc, bảo vệ và thu hồi toàn bộ tệp chứa bí mật trên Pi mượn.

Hệ thống chỉ vận hành tự động khi Pi còn nguồn, kết nối MQTT và dữ liệu cảm biến cần thiết. Khi Pi ngừng hoạt động, ESP32 tiếp tục FSM an toàn của firmware hiện hữu, còn bộ lập lịch không thể gửi lệnh mới. Kịch bản Pi thật cần thực hiện khi có phần cứng.
