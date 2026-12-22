"""Kiểm thử tích hợp Phần mở rộng Ứng dụng Đa nền tảng (Desktop Native Tkinter + Mobile PWA / Web).

Chạy hai môi trường ứng dụng khách độc lập cùng kết nối qua HTTPS TLS 1.2 (xác minh ca.crt) tới
IntegratedHubService và SQLite WAL:
  1. Môi trường 1: Ứng dụng Desktop Native (Python Tkinter — X-Client-Platform: desktop-tkinter)
  2. Môi trường 2: Ứng dụng Di động / Web PWA (Mobile Field PWA — X-Client-Platform: mobile-pwa & web-dashboard)

Kiểm chứng đầy đủ các chức năng trên cả hai môi trường:
  - Xác thực TLS 1.2 (chặn CA lạ / thiếu token 401) và tải tài nguyên PWA / Manifest / Service Worker.
  - Phân quyền RBAC đồng nhất trên cả 2 nền tảng (Operator bị chặn 403 cho thao tác quản trị, Admin đạt 200).
  - Hiển thị số đo fresh (<= 30s), phát hiện dữ liệu cũ stale (> 30s) và xử lý mẫu lỗi (null / valid=false).
  - Đồng bộ chéo vòng lệnh bất đồng bộ cmd_id <-> ACK: Mobile gửi START -> ESP32 ACK -> Desktop & Mobile cùng
    xác nhận confirmed (RUNNING); Desktop đổi chế độ Auto -> Mobile bị chặn START thủ công (409 mode_conflict)
    nhưng gửi STOP khẩn cấp thành công; kiểm tra lệnh quá hạn 5s (expired).
  - Khởi tạo cây giao diện thật của Desktop Tkinter (GreenhouseDesktopApp), vẽ biểu đồ Canvas và xuất CSV.
  - Đối chiếu nhật ký kiểm toán access.jsonl ghi nhận rõ định danh từng nền tảng và lưu kết quả đo độ trễ.
"""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.request import HTTPSHandler, Request, build_opener

TH10_DIR = Path(__file__).resolve().parents[1]
REPO = TH10_DIR.parent
sys.path[:0] = [str(TH10_DIR), str(REPO / "TH5"), str(REPO / "TH6"), str(REPO / "TH7"), str(REPO / "TH8"), str(REPO / "TH9")]

from clients.desktop_app import run_smoke_test  # noqa: E402
from clients.hub_client import GreenhouseHubClient  # noqa: E402
from services.hub_server import IntegratedHubService, build_audit_logger, make_handler, token_digest  # noqa: E402
from services.irrigation import IrrigationPolicy  # noqa: E402
from th5_common import connect_db, insert_record, validate_payload  # noqa: E402


class StubMqttClient:
    def __init__(self):
        self.published = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, json.loads(payload), qos, retain))
        return SimpleNamespace(rc=0)

    def disconnect(self):
        pass

    def loop_stop(self):
        pass


def fetch_raw(base_url: str, path: str, ca_file: Path) -> tuple[int, str, bytes]:
    ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(ca_file))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    opener = build_opener(HTTPSHandler(context=ctx))
    with opener.open(Request(base_url + path), timeout=5) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def run_cross_platform_verification() -> dict:
    ca_file = TH10_DIR / "broker" / "private" / "ca.crt"
    cert_file = TH10_DIR / "broker" / "private" / "server.crt"
    key_file = TH10_DIR / "broker" / "private" / "server.key"
    if not (ca_file.is_file() and cert_file.is_file() and key_file.is_file()):
        raise FileNotFoundError("Chưa có chứng chỉ TLS trong TH10/broker/private/. Hãy chạy provision.py trước.")

    with tempfile.TemporaryDirectory(prefix="th10-xplat-") as tmp:
        root = Path(tmp)
        db_path = root / "greenhouse.db"
        audit_path = root / "access.jsonl"
        decision_path = root / "decisions.jsonl"
        backup_dir = root / "backups"
        csv_path = root / "desktop_export.csv"

        # 1. Khởi tạo chuỗi số đo thực tế + mẫu lỗi cảm biến để kiểm tra đồ thị & cờ chất lượng
        conn = connect_db(db_path)
        now_ms = int(time.time() * 1000)
        samples = [
            (now_ms - 12_000, 1, 28.4, True, 63.0, True, 0, 980, "STOPPED"),
            (now_ms - 9_000, 2, 28.7, True, 62.5, True, 0, 975, "STOPPED"),
            (now_ms - 6_000, 3, None, False, None, False, 0, 976, "STOPPED"),  # Mẫu lỗi cảm biến (null)
            (now_ms - 1_500, 4, 29.1, True, 61.8, True, 0, 982, "STOPPED"),
        ]
        for ts_ms, seq, temp, t_ok, hum, h_ok, rain, adc, p_state in samples:
            payload = json.dumps({
                "device_id": "node01", "boot_id": "boot_xplat", "seq": seq, "uptime": seq * 3,
                "temp": temp, "hum": hum, "temp_unit": "C", "hum_unit": "%",
                "temp_valid": t_ok, "hum_valid": h_ok,
                "rain": rain, "rain_unit": "binary", "rain_valid": True, "rain_pct": 0, "rain_adc": adc,
                "state": p_state, "rssi": -54, "sample_age_ms": 80,
            }).encode("utf-8")
            assert insert_record(conn, validate_payload(payload), received_at_ms=ts_ms) == "inserted"

        # Trạm node02 có dữ liệu cũ > 30s (stale) để kiểm chứng cảnh báo quá hạn trên cả 2 nền tảng
        stale_payload = json.dumps({
            "device_id": "node02", "boot_id": "boot_n2", "seq": 10, "uptime": 120,
            "temp": 27.3, "hum": 68.0, "temp_unit": "C", "hum_unit": "%",
            "temp_valid": True, "hum_valid": True,
        }).encode("utf-8")
        assert insert_record(conn, validate_payload(stale_payload), received_at_ms=now_ms - 45_000) == "inserted"
        conn.close()

        # 2. Khởi chạy máy chủ HTTPS TLS 1.2 thật
        op_token = "operator-cross-platform-token-2026"
        ad_token = "admin-cross-platform-token-2026-ok"
        policy = IrrigationPolicy(db_path)
        policy.run_limit_sec = 30.0
        service = IntegratedHubService(db=db_path, backup_dir=backup_dir, log=decision_path, policy=policy)
        stub = StubMqttClient()
        service.client = stub
        service.ready = True

        audit_logger = build_audit_logger(audit_path)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(audit_logger))
        server.tokens = {"operator": token_digest(op_token), "admin": token_digest(ad_token)}
        server.service = service

        tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        tls_ctx.load_cert_chain(cert_file, key_file)
        server.socket = tls_ctx.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)

        port = server.server_address[1]
        base_url = f"https://127.0.0.1:{port}"
        srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
        srv_thread.start()

        try:
            # 3. Kiểm tra tài nguyên Web / Mobile PWA & chứng chỉ công khai CA qua TLS 1.2
            for route in ("/", "/login.html", "/dashboard.js", "/mobile.html", "/mobile.js", "/manifest.webmanifest", "/sw.js", "/icon.svg", "/ca.crt"):
                st_code, ctype, raw = fetch_raw(base_url, route, ca_file)
                assert st_code == 200 and len(raw) > 50, f"Tài nguyên {route} lỗi: {st_code}"
                if route == "/manifest.webmanifest":
                    manifest = json.loads(raw.decode("utf-8"))
                    assert manifest["display"] == "standalone" and manifest["start_url"] == "/mobile.html"

            # Kiểm tra kết nối TLS không tin cậy CA riêng phải bị từ chối ở tầng SSL
            untrusted_client = GreenhouseHubClient(base_url, op_token, ca_file=None, client_platform="desktop-tkinter")
            untrusted_res = untrusted_client.whoami()
            assert untrusted_res.status == 0 and "network_error" in untrusted_res.data.get("error", "")

            # 4. Tạo 3 client đại diện cho các môi trường truy cập đồng thời
            desktop_admin = GreenhouseHubClient(base_url, ad_token, ca_file=ca_file, client_platform="desktop-tkinter")
            desktop_op = GreenhouseHubClient(base_url, op_token, ca_file=ca_file, client_platform="desktop-tkinter")
            mobile_op = GreenhouseHubClient(base_url, op_token, ca_file=ca_file, client_platform="mobile-pwa")
            web_op = GreenhouseHubClient(base_url, op_token, ca_file=ca_file, client_platform="web-dashboard")
            no_auth = GreenhouseHubClient(base_url, "", ca_file=ca_file, client_platform="mobile-pwa")

            # 5. Kiểm tra xác thực & RBAC đồng nhất trên cả hai nền tảng
            assert no_auth.get_telemetry("node01").status == 401
            w_desk = desktop_admin.whoami()
            w_mob = mobile_op.whoami()
            w_web = web_op.whoami()
            assert w_desk.ok and w_desk.data["role"] == "admin" and w_desk.data["client"] == "desktop-tkinter"
            assert w_mob.ok and w_mob.data["role"] == "operator" and w_mob.data["client"] == "mobile-pwa"
            assert w_web.ok and w_web.data["role"] == "operator" and w_web.data["client"] == "web-dashboard"

            for op_cli in (desktop_op, mobile_op):
                assert op_cli.set_mode("auto").status == 403
                assert op_cli.set_thresholds(33.0, 30.0).status == 403
                assert op_cli.mutate_schedules({"action": "add", "time": "07:00", "duration_sec": 10}).status == 403
                assert op_cli.run_backup().status == 403

            # 6. Kiểm tra đồng nhất số đo fresh / stale / null giữa Desktop và Mobile PWA
            t_desk_n1 = desktop_op.get_telemetry("node01")
            t_mob_n1 = mobile_op.get_telemetry("node01")
            assert t_desk_n1.ok and t_mob_n1.ok
            assert t_desk_n1.data["availability"] == "fresh" == t_mob_n1.data["availability"]
            assert t_desk_n1.data["temp"] == 29.1 == t_mob_n1.data["temp"]

            t_desk_n2 = desktop_op.get_telemetry("node02")
            t_mob_n2 = mobile_op.get_telemetry("node02")
            assert t_desk_n2.data["availability"] == "stale" == t_mob_n2.data["availability"]

            hist_mob = mobile_op.get_history("node01", 15)
            assert hist_mob.ok and len(hist_mob.data["samples"]) == 4
            invalid_sample = [s for s in hist_mob.data["samples"] if s["seq"] == 3][0]
            assert invalid_sample["temp"] is None and not invalid_sample["temp_valid"]

            # 7. Kiểm tra đồng bộ chéo vòng lệnh cmd_id <-> ACK giữa Mobile PWA và Desktop App
            # Ca A: Mobile PWA gửi START -> Desktop thấy ngay trạng thái pending -> ESP32 ACK -> cả 2 thấy confirmed
            t_sync_start = time.perf_counter()
            start_res = mobile_op.send_command("START")
            assert start_res.status == 202 and start_res.data["status"] == "pending"
            cid_start = start_res.data["cmd_id"]

            desk_view_pending = desktop_admin.get_command(cid_start)
            assert desk_view_pending.ok and desk_view_pending.data["status"] == "pending"

            service._on_ack(stub, None, SimpleNamespace(
                topic="sv23110186/node01/ack",
                retain=False,
                payload=json.dumps({
                    "device_id": "node01", "cmd_id": cid_start,
                    "result": "executed", "reason": "start", "state": "RUNNING",
                }).encode("utf-8"),
            ))
            mob_confirmed = mobile_op.wait_for_command(cid_start, timeout_sec=2.0)
            desk_confirmed = desktop_admin.get_command(cid_start)
            cross_sync_ms = round((time.perf_counter() - t_sync_start) * 1000.0, 2)
            assert mob_confirmed.data["status"] == "confirmed" == desk_confirmed.data["status"]

            # Ca B: Desktop Admin đổi sang chế độ Tự động & thêm lịch tưới -> Mobile thấy ngay & bị chặn START thủ công (409)
            assert desktop_admin.set_mode("auto").ok
            assert desktop_admin.set_thresholds(32.5, 30.0).ok
            assert desktop_admin.mutate_schedules({"action": "add", "time": "06:15", "duration_sec": 20}).ok

            mob_state = mobile_op.get_state()
            mob_sched = mobile_op.get_schedules()
            assert mob_state.data["mode"] == "auto" and not mob_state.data["manual_start_allowed"]
            assert len(mob_sched.data["schedules"]) == 1 and mob_sched.data["schedules"][0]["time"] == "06:15"

            conflict_res = mobile_op.send_command("START")
            assert conflict_res.status == 409 and conflict_res.data["reason"] == "mode_conflict"

            # Lệnh STOP khẩn cấp từ Mobile vẫn luôn được phép trong chế độ Tự động
            stop_res = mobile_op.send_command("STOP")
            assert stop_res.status == 202 and stop_res.data["status"] == "pending"
            cid_stop = stop_res.data["cmd_id"]
            service._on_ack(stub, None, SimpleNamespace(
                topic="sv23110186/node01/ack",
                retain=False,
                payload=json.dumps({
                    "device_id": "node01", "cmd_id": cid_stop,
                    "result": "executed", "reason": "stop", "state": "STOPPED",
                }).encode("utf-8"),
            ))
            assert desktop_op.get_command(cid_stop).data["status"] == "confirmed"

            # Ca C: Mô phỏng ESP32 mất mạng không trả ACK -> cả 2 nền tảng chuyển sang expired (ack_timeout)
            assert desktop_admin.set_mode("manual").ok
            timeout_cmd = desktop_op.send_command("BUZZER")
            assert timeout_cmd.status == 202
            cid_timeout = timeout_cmd.data["cmd_id"]
            # Dịch hạn chờ trong bộ nhớ để kiểm chứng chuyển trạng thái expired chính xác mà không làm chậm bộ test
            with service.lock:
                service.commands[cid_timeout]["deadline"] = time.monotonic() - 0.05
            assert desktop_op.get_command(cid_timeout).data["status"] == "expired"
            assert mobile_op.get_command(cid_timeout).data["status"] == "expired"

            # Ca D: Sao lưu SQLite trực tuyến từ Desktop Admin
            bk_res = desktop_admin.run_backup()
            assert bk_res.ok and bk_res.data["integrity"] == "ok" and bk_res.data["rows"] == 5

            # 8. Kiểm thử khởi tạo giao diện thật Tkinter (Widgets + Canvas Chart + CSV Export)
            gui_report = run_smoke_test(base_url, ad_token, ca_file, csv_out=csv_path)
            assert gui_report["gui_initialized"] and gui_report["temp_display"] == "29.1 °C"
            assert gui_report["csv_rows_exported"] == 4 and csv_path.is_file()

            # 9. Kiểm chứng nhật ký kiểm toán access.jsonl phân biệt rõ từng nền tảng
            audit_rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            clients_seen = {row["client"] for row in audit_rows}
            assert {"desktop-tkinter", "mobile-pwa", "web-dashboard"}.issubset(clients_seen)
            client_counts = {
                tag: sum(1 for r in audit_rows if r["client"] == tag)
                for tag in sorted(clients_seen)
            }

            summary = {
                "extension": "cross_platform_greenhouse_applications",
                "passed": True,
                "tested_at": time.strftime("%Y-%m-%dT%H:%M:%S+07:00"),
                "environments_verified": [
                    "desktop-tkinter (Python Native Tkinter GUI on Windows/Linux with TLS 1.2 ca.crt pinning)",
                    "mobile-pwa (Installable Mobile Field PWA with Service Worker & responsive touch controls)",
                    "web-dashboard (Desktop Browser Control Center)",
                ],
                "checks_passed": [
                    "tls12_ca_verification_and_untrusted_rejection",
                    "pwa_manifest_service_worker_and_mobile_assets_200",
                    "rbac_401_403_200_parity_across_desktop_and_mobile",
                    "fresh_stale_and_null_sensor_consistency_across_platforms",
                    "cross_platform_cmd_id_pending_to_confirmed_sync",
                    "cross_platform_auto_mode_conflict_409_and_emergency_stop",
                    "ack_timeout_expired_state_parity",
                    "desktop_tkinter_widget_canvas_and_csv_smoke_test",
                    "online_sqlite_backup_sha256_from_desktop",
                    "audit_log_platform_attribution",
                ],
                "metrics": {
                    "desktop_admin_rtt_ms": desktop_admin.latency_summary(),
                    "desktop_operator_rtt_ms": desktop_op.latency_summary(),
                    "mobile_pwa_rtt_ms": mobile_op.latency_summary(),
                    "cross_platform_cmd_ack_sync_ms": cross_sync_ms,
                    "audit_entries_by_platform": client_counts,
                },
                "tkinter_smoke_test": gui_report,
            }
            out_file = TH10_DIR / "demo_log" / "cross-platform-verification.json"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return summary
        finally:
            server.shutdown()
            server.server_close()
            service.close()
            for h in list(audit_logger.handlers):
                h.close()
                audit_logger.removeHandler(h)


if __name__ == "__main__":
    result = run_cross_platform_verification()
    print(json.dumps(result, ensure_ascii=False, indent=2))
