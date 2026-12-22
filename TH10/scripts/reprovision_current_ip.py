"""Đồng bộ tự động chứng chỉ TLS (SAN) và secrets.h sang địa chỉ IPv4 hiện tại của Laptop.

Đọc cấu hình Wi-Fi và mật khẩu node hiện có từ TH10/firmware/include/node01|node02/secrets.h
trong bộ nhớ (tuyệt đối không in mật khẩu ra màn hình), sao lưu thư mục broker/private cũ ra
thư mục người dùng, gọi provision.py sinh chứng chỉ SAN mới cho IP hiện tại và cập nhật secrets.h.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

TH10_DIR = Path(__file__).resolve().parents[1]


def _extract_define(text: str, name: str) -> str:
    m = re.search(rf'#define\s+{re.escape(name)}\s+"([^"]*)"', text)
    if not m:
        raise ValueError(f"Không tìm thấy #define {name} trong secrets.h hiện tại.")
    return m.group(1)


def read_current_mqtt_host() -> str | None:
    p1 = TH10_DIR / "firmware" / "include" / "node01" / "secrets.h"
    if not p1.is_file():
        return None
    txt = p1.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r'#define\s+MQTT_HOST\s+"([^"]*)"', txt)
    return m.group(1) if m else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("broker_host", help="Địa chỉ IPv4 hiện tại của Laptop trên mạng Wi-Fi")
    parser.add_argument("--check-only", action="store_true", help="Chỉ in MQTT_HOST hiện tại rồi thoát")
    args = parser.parse_args()

    cur_host = read_current_mqtt_host()
    if args.check_only:
        print(cur_host or "")
        return

    n1_file = TH10_DIR / "firmware" / "include" / "node01" / "secrets.h"
    n2_file = TH10_DIR / "firmware" / "include" / "node02" / "secrets.h"
    if not n1_file.is_file() or not n2_file.is_file():
        raise SystemExit("Chưa có tệp secrets.h trong TH10/firmware/include/node01 hoặc node02.")

    n1_txt = n1_file.read_text(encoding="utf-8", errors="ignore")
    n2_txt = n2_file.read_text(encoding="utf-8", errors="ignore")

    wifi_ssid = _extract_define(n1_txt, "WIFI_SSID")
    wifi_pw = _extract_define(n1_txt, "WIFI_PASSWORD")
    pw_node01 = _extract_define(n1_txt, "MQTT_PASSWORD")
    pw_node02 = _extract_define(n2_txt, "MQTT_PASSWORD")
    ntp_host = "time.google.com"
    try:
        ntp_host = _extract_define(n1_txt, "MQTT_NTP_HOST")
    except ValueError:
        pass

    pw_ingest = os.environ.get("TH10_INGEST_PASSWORD", "th8_ingest_23110186_sec!")
    pw_control = os.environ.get("TH10_CONTROL_PASSWORD", "th8_control_23110186_sec!")

    private_dir = TH10_DIR / "broker" / "private"
    if private_dir.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = Path.home() / f"th10-broker-private-bak-{stamp}"
        shutil.move(str(private_dir), str(backup_dir))
        print(f"[1/3] Đã sao lưu bộ chứng chỉ cũ sang: {backup_dir}")

    child_env = {
        **os.environ,
        "WIFI_SSID": wifi_ssid,
        "WIFI_PASSWORD": wifi_pw,
        "TH8_PW_NODE01": pw_node01,
        "TH8_PW_NODE02": pw_node02,
        "TH8_PW_INGEST_SERVICE": pw_ingest,
        "TH8_PW_CONTROL_SERVICE": pw_control,
    }

    print(f"[2/3] Đang tạo chứng chỉ TLS có SAN cho IP {args.broker_host} (Wi-Fi: {wifi_ssid})...")
    subprocess.run(
        [sys.executable, str(TH10_DIR / "broker" / "provision.py"), args.broker_host, "127.0.0.1", "localhost"],
        env=child_env,
        check=True,
    )

    print(f"[3/3] Đang cập nhật secrets.h cho node01 & node02 với IP {args.broker_host}...")
    subprocess.run(
        [sys.executable, str(TH10_DIR / "scripts" / "make_secrets.py"), args.broker_host, "--ntp", ntp_host],
        env=child_env,
        check=True,
    )
    print("HOÀN TẤT ĐỒNG BỘ CHỨNG CHỈ & SECRETS.H!")


if __name__ == "__main__":
    main()
