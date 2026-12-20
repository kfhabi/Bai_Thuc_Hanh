"""Tạo CA thử nghiệm, chứng chỉ broker/HTTPS có SAN và tài khoản Mosquitto cho TH10."""

from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "TH8" / "broker"))
import provision as th8_provision  # noqa: E402


if __name__ == "__main__":
    # Tạo tệp riêng tư ngay trong TH10/broker/private (đã loại khỏi Git).
    th8_provision.BROKER_DIR = Path(__file__).resolve().parent
    th8_provision.main()
