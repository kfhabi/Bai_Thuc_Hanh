"""Chạy Hub HTTPS thử nghiệm tương tác độc lập (không cần Docker/ESP32) để test đa nền tảng.

Sử dụng cơ sở dữ liệu SQLite tạm thời tách biệt hoàn toàn với TH10/data/greenhouse.db thật,
tự động bơm dữ liệu mô phỏng 2 node (node01, node02) mỗi 3 giây và giả lập phản hồi ACK (~120ms)
khi người dùng bấm nút trên Desktop Native App (desktop_app.py) hoặc Mobile PWA (/mobile.html).
"""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

TH10_DIR = Path(__file__).resolve().parents[1]
REPO = TH10_DIR.parent
sys.path[:0] = [
    str(TH10_DIR),
    str(REPO / "TH5"),
    str(REPO / "TH6"),
    str(REPO / "TH7"),
    str(REPO / "TH8"),
    str(REPO / "TH9"),
]

from services.hub_server import IntegratedHubService, build_audit_logger, make_handler, token_digest  # noqa: E402
from services.irrigation import IrrigationPolicy  # noqa: E402
from services.web_accounts import load_browser_auth  # noqa: E402
from th5_common import connect_db, insert_record, validate_payload  # noqa: E402


class InteractiveAckLoopback:
    """Giả lập phản hồi ACK từ mạch ESP32 để kiểm thử tương tác giao diện khi chưa cắm mạch thật."""

    def __init__(self):
        self.service: IntegratedHubService | None = None
        self.pump_state = "STOPPED"
        self.run_limit_sec = 30.0
        self.duty_pct = 75
        self.rest_sec = 6.0
        self.led_mode = 0
        self.buzzer_on = False

    def publish(self, topic: str, payload: str, qos: int = 1, retain: bool = False):
        try:
            msg = json.loads(payload)
        except ValueError:
            return SimpleNamespace(rc=0)

        cmd_id = msg.get("cmd_id")
        cmd = str(msg.get("cmd") or "").upper()

        def _respond():
            time.sleep(0.12)
            svc = self.service
            if svc is None or not cmd_id:
                return
            reason = f"sandbox_{cmd.lower()}"
            if cmd in ("START", "PUMP_ON"):
                self.pump_state = "RUNNING"
                if "run_limit_sec" in msg:
                    self.run_limit_sec = float(msg["run_limit_sec"])
                if "duty_pct" in msg:
                    self.duty_pct = int(msg["duty_pct"])
                reason = "start"
            elif cmd in ("STOP", "PUMP_OFF"):
                self.pump_state = "STOPPED"
                self.buzzer_on = False
                reason = "stop"
            elif cmd == "RESET":
                self.pump_state = "STOPPED"
                self.buzzer_on = False
                reason = "fault_reset"
            elif cmd == "SET_LIMIT":
                self.run_limit_sec = float(msg.get("run_limit_sec", self.run_limit_sec))
                reason = "limit_updated"
            elif cmd == "SET_DUTY":
                self.duty_pct = int(msg.get("duty_pct", self.duty_pct))
                reason = "duty_updated"
            elif cmd == "SET_REST":
                self.rest_sec = float(msg.get("rest_sec", self.rest_sec))
                reason = "rest_updated"
            elif cmd == "STRIP_ON":
                self.led_mode = 1
                reason = "strip_on"
            elif cmd == "STRIP_BLINK":
                self.led_mode = 2
                reason = "strip_blink"
            elif cmd == "STRIP_OFF":
                self.led_mode = 0
                reason = "strip_off"
            elif cmd == "BUZZER":
                self.buzzer_on = True
                reason = "buzzer_beep"
            elif cmd == "MELODY":
                self.buzzer_on = True
                reason = "buzzer_melody"
            elif cmd == "BUZZER_OFF":
                self.buzzer_on = False
                reason = "buzzer_off"

            ack_payload = json.dumps({
                "device_id": "node01",
                "cmd_id": cmd_id,
                "result": "executed",
                "duplicate": False,
                "reason": reason,
                "state": self.pump_state,
            }).encode("utf-8")
            svc._on_ack(
                self,
                None,
                SimpleNamespace(topic="sv23110186/node01/ack", retain=False, payload=ack_payload),
            )

        threading.Thread(target=_respond, daemon=True).start()
        return SimpleNamespace(rc=0)

    def disconnect(self):
        pass

    def loop_stop(self):
        pass


def detect_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def _build_telemetry_bytes(
    device_id: str,
    seq: int,
    temp: float | None,
    hum: float | None,
    *,
    pump_state: str = "STOPPED",
    duty_pct: int = 75,
    led_mode: int = 0,
    buzzer_on: bool = False,
    rain: int = 0,
    adc: int = 980,
) -> bytes:
    doc: dict[str, object] = {
        "device_id": device_id,
        "boot_id": f"sandbox_{device_id}",
        "seq": seq,
        "uptime": seq * 3,
        "uptime_unit": "s",
        "sample_age_ms": 14,
        "sensor_status": "ok" if temp is not None else "sensor_error",
        "temp": temp,
        "hum": hum,
        "temp_unit": "C",
        "hum_unit": "%",
        "temp_valid": temp is not None,
        "hum_valid": hum is not None,
        "rssi": -53,
    }
    if device_id == "node01":
        is_running = pump_state == "RUNNING"
        doc.update({
            "rain": rain,
            "rain_unit": "binary",
            "rain_valid": True,
            "rain_pct": 0 if rain == 0 else 65,
            "rain_adc": adc,
            "state": pump_state,
            "pump": 1 if is_running else 0,
            "pump_duty": duty_pct if is_running else 0,
            "pump_target_duty": duty_pct,
            "ledArray": led_mode,
            "ledG": 1 if is_running else 0,
            "ledR": 1 if pump_state == "FAULT" else 0,
            "buzzer": 1 if buzzer_on else 0,
            "lcd": 1,
        })
    return json.dumps(doc).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--insecure-http", action="store_true")
    parser.add_argument("--accounts-db", type=Path, help="Giữ tài khoản demo trong SQLite riêng giữa các phiên chạy")
    parser.add_argument("--self-check", action="store_true", help="Khởi động nhanh 1 chu kỳ rồi đóng sạch")
    args = parser.parse_args()

    op_token = os.environ.get("TH10_OPERATOR_TOKEN", "op_token_23110186_greenhouse_th10!")
    ad_token = os.environ.get("TH10_ADMIN_TOKEN", "ad_token_23110186_greenhouse_th10!")
    cert_file = TH10_DIR / "broker" / "private" / "server.crt"
    key_file = TH10_DIR / "broker" / "private" / "server.key"

    with tempfile.TemporaryDirectory(prefix="th10_sandbox_", ignore_cleanup_errors=True) as tmp_str:
        tmp = Path(tmp_str)
        db_path = tmp / "sandbox_greenhouse.db"
        audit_path = tmp / "sandbox_access.jsonl"
        decision_path = tmp / "sandbox_decisions.jsonl"
        backup_dir = tmp / "backups"
        accounts_db = args.accounts_db or tmp / "sandbox_accounts.db"
        if accounts_db.resolve() == (TH10_DIR / "data" / "accounts.db").resolve():
            parser.error("Sandbox cần dùng cơ sở dữ liệu tài khoản riêng với hệ thống thật.")
        browser_auth = load_browser_auth(accounts_db, demo=True)

        conn = connect_db(db_path)
        now_ms = int(time.time() * 1000)
        for idx in range(15):
            ts_ms = now_ms - (14 - idx) * 60_000
            t1 = round(28.2 + 1.6 * math.sin(idx / 2.2), 1)
            h1 = round(64.5 - 3.8 * math.sin(idx / 2.2), 1)
            insert_record(conn, validate_payload(_build_telemetry_bytes("node01", idx + 1, t1, h1)), received_at_ms=ts_ms)
            insert_record(conn, validate_payload(_build_telemetry_bytes("node02", idx + 1, round(t1 - 0.8, 1), round(h1 + 2.3, 1))), received_at_ms=ts_ms)
        conn.close()

        policy = IrrigationPolicy(db_path)
        policy.run_limit_sec = 30.0
        service = IntegratedHubService(db=db_path, backup_dir=backup_dir, log=decision_path, policy=policy)
        loopback = InteractiveAckLoopback()
        loopback.service = service
        service.client = loopback
        service.ready = True

        audit_logger = build_audit_logger(audit_path)
        server = ThreadingHTTPServer((args.bind, args.port), make_handler(audit_logger))
        server.tokens = {"operator": token_digest(op_token), "admin": token_digest(ad_token)}
        server.browser_auth = browser_auth
        server.service = service
        server.data_source = "sandbox"

        scheme = "http"
        if not args.insecure_http:
            if not cert_file.is_file() or not key_file.is_file():
                raise SystemExit(f"Không tìm thấy chứng chỉ TLS tại {cert_file}. Hãy thêm --insecure-http hoặc chạy provision.py.")
            tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            tls_ctx.load_cert_chain(cert_file, key_file)
            server.socket = tls_ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
            scheme = "https"

        actual_port = server.server_address[1]
        stop_evt = threading.Event()

        def _feed_telemetry():
            seq = 16
            feed_conn = connect_db(db_path)
            try:
                while not stop_evt.is_set():
                    ts_ms = int(time.time() * 1000)
                    phase = seq / 3.0
                    t_cur = round(28.5 + 1.5 * math.sin(phase), 1)
                    h_cur = round(63.5 - 3.2 * math.sin(phase), 1)
                    raw1 = _build_telemetry_bytes(
                        "node01",
                        seq,
                        t_cur,
                        h_cur,
                        pump_state=loopback.pump_state,
                        duty_pct=loopback.duty_pct,
                        led_mode=loopback.led_mode,
                        buzzer_on=loopback.buzzer_on,
                    )
                    raw2 = _build_telemetry_bytes("node02", seq, round(t_cur - 0.8, 1), round(h_cur + 2.4, 1))
                    insert_record(feed_conn, validate_payload(raw1), received_at_ms=ts_ms)
                    insert_record(feed_conn, validate_payload(raw2), received_at_ms=ts_ms)
                    seq += 1
                    stop_evt.wait(3.0)
            finally:
                feed_conn.close()

        feeder = threading.Thread(target=_feed_telemetry, daemon=True)
        feeder.start()

        if args.self_check:
            t_srv = threading.Thread(target=server.serve_forever, daemon=True)
            t_srv.start()
            time.sleep(0.3)
            stop_evt.set()
            feeder.join(timeout=2.0)
            server.shutdown()
            server.server_close()
            for h in list(audit_logger.handlers):
                h.close()
                audit_logger.removeHandler(h)
            print(f"SANDBOX_SELF_CHECK_OK {scheme}://127.0.0.1:{actual_port}")
            return

        lan_ips = detect_lan_ips()
        print("=" * 68)
        print(" [SANDBOX MÔ PHỎNG ĐA NỀN TẢNG — CƠ SỞ DỮ LIỆU TẠM TÁCH BIỆT]")
        print(f" 1. Web Dashboard (PC)    : {scheme}://127.0.0.1:{actual_port}/")
        print(f" 2. Mobile PWA (Trên PC)  : {scheme}://127.0.0.1:{actual_port}/mobile.html")
        for ip in lan_ips:
            print(f"    Mobile PWA (Điện thoại): {scheme}://{ip}:{actual_port}/mobile.html")
            print(f"    Tải chứng chỉ CA LAN   : {scheme}://{ip}:{actual_port}/ca.crt")
        print(" 3. Desktop Native App    : Mở cửa sổ PowerShell thứ 2 và chạy:")
        print("    .\\TH10\\scripts\\run_desktop_app.ps1 -Role admin")
        print(" (Nhấn Ctrl+C để dừng máy chủ thử nghiệm)")
        print("=" * 68)

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nĐang dừng Sandbox thử nghiệm...")
        finally:
            stop_evt.set()
            feeder.join(timeout=2.0)
            server.server_close()
            for h in list(audit_logger.handlers):
                h.close()
                audit_logger.removeHandler(h)


if __name__ == "__main__":
    main()
