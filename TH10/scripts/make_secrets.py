"""Sinh firmware/include/node01|node02/secrets.h cho TH10 từ biến môi trường + broker/private/ca.crt.

Không ghi mật khẩu vào Git: secrets.h đã nằm trong TH10/.gitignore.

Ví dụ (PowerShell):
    $env:WIFI_SSID = "VJU Office"; $env:WIFI_PASSWORD = "..."
    $env:TH8_PW_NODE01 = "..."; $env:TH8_PW_NODE02 = "..."
    python TH10/scripts/make_secrets.py 172.16.51.0
"""

import argparse
import os
from pathlib import Path

TH10_DIR = Path(__file__).resolve().parents[1]


def need(name: str) -> str:
    val = os.environ.get(name, "")
    if not val:
        raise SystemExit(f"Thiếu biến môi trường {name}")
    if '"' in val or "\\" in val:
        raise SystemExit(f"{name} không được chứa dấu \" hoặc \\")
    return val


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("broker_host", help="IP/DNS của broker, phải nằm trong SAN của server.crt")
    parser.add_argument("--ntp", default="time.google.com")
    args = parser.parse_args()

    ca_file = TH10_DIR / "broker" / "private" / "ca.crt"
    if not ca_file.exists():
        raise SystemExit(f"Chưa có {ca_file}; hãy chạy TH10/broker/provision.py trước")
    ca = ca_file.read_text(encoding="ascii").strip()
    ssid, wifi_pw = need("WIFI_SSID"), need("WIFI_PASSWORD")

    common = (
        "#pragma once\n"
        f'#define WIFI_SSID "{ssid}"\n'
        f'#define WIFI_PASSWORD "{wifi_pw}"\n'
        f'#define MQTT_HOST "{args.broker_host}"\n'
        "#define MQTT_PORT 8883\n"
    )
    ca_block = f'static const char MQTT_CA_CERT[] = R"PEM(\n{ca}\n)PEM";\n'

    files = {
        "node01": common + '#define MQTT_USER "node01"\n'
        + f'#define MQTT_PASSWORD "{need("TH8_PW_NODE01")}"\n'
        + f'#define MQTT_NTP_HOST "{args.ntp}"\n' + ca_block,
        "node02": common + '#define MQTT_USERNAME "node02"\n'
        + f'#define MQTT_PASSWORD "{need("TH8_PW_NODE02")}"\n'
        + ca_block + f'#define TH9_NTP_SERVER "{args.ntp}"\n',
    }
    for node, text in files.items():
        out = TH10_DIR / "firmware" / "include" / node / "secrets.h"
        out.write_text(text, encoding="ascii")
        print(f"Đã ghi {out}")


if __name__ == "__main__":
    main()
