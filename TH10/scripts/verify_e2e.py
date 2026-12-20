"""Kiểm chứng tích hợp phần mềm end-to-end cho TH10 (TH5 + TH6 + TH7 + TH8 + TH9).

LƯU Ý: Đây là kịch bản kiểm thử tích hợp phần mềm cục bộ dùng stub MQTT để kiểm tra
logic SQLite WAL, chống trùng, vòng lệnh-ACK/timeout, luật tự động TH7, phân quyền RBAC
401/403/200 và sao lưu SHA-256. Kịch bản này KHÔNG thay thế phiên kiểm chứng trên phần cứng
mô hình nhà kính thật theo yêu cầu đề TH10.
"""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TH10_DIR = Path(__file__).resolve().parents[1]
REPO = TH10_DIR.parent
sys.path[:0] = [str(TH10_DIR), str(REPO / "TH5"), str(REPO / "TH6"), str(REPO / "TH7"), str(REPO / "TH9")]

from rule.rule_engine import RuleEngine  # noqa: E402
from services.hub_server import IntegratedHubService, build_audit_logger, make_handler, token_digest  # noqa: E402
from th5_common import connect_db, insert_record, validate_payload  # noqa: E402


class StubMqttClient:
    """Stub nhẹ mô phỏng publish/ACK tại tầng kiểm thử phần mềm."""

    def __init__(self):
        self.published = []

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, json.loads(payload), qos, retain))
        return SimpleNamespace(rc=0)

    def disconnect(self):
        pass

    def loop_stop(self):
        pass


def http_json(base, method, path, token=None, body=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = Request(base + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def run_verification():
    with tempfile.TemporaryDirectory(prefix="th10-verify-") as tmp:
        root = Path(tmp)
        db_path = root / "greenhouse.db"
        audit_path = root / "access.jsonl"
        decision_path = root / "decisions.jsonl"
        backup_dir = root / "backups"

        # 1. TH5 + TH9: Ghi đa node + kiểm chống trùng boot_id/seq
        conn = connect_db(db_path)
        now_ms = int(time.time() * 1000)
        p1 = json.dumps({
            "device_id": "node01", "boot_id": "boot0001", "seq": 1, "uptime": 30,
            "temp": 29.5, "hum": 64.0, "temp_unit": "C", "hum_unit": "%",
            "temp_valid": True, "hum_valid": True,
            "rain": 0, "rain_unit": "binary", "rain_valid": True, "rain_pct": 0, "rain_adc": 1018,
            "state": "STOPPED", "rssi": -58, "sample_age_ms": 120,
        }).encode()
        p2 = json.dumps({
            "device_id": "node02", "boot_id": "boot0002", "seq": 1, "uptime": 45,
            "temp": 28.8, "hum": 66.0, "temp_unit": "C", "hum_unit": "%",
            "temp_valid": True, "hum_valid": True,
        }).encode()
        assert insert_record(conn, validate_payload(p1), received_at_ms=now_ms - 500) == "inserted"
        assert insert_record(conn, validate_payload(p1), received_at_ms=now_ms - 400) == "duplicate"
        assert insert_record(conn, validate_payload(p2), received_at_ms=now_ms - 300) == "inserted"
        conn.close()

        # 2. Khởi chạy IntegratedHubService (không mở kết nối broker thật)
        op_token = "operator-secret-token-2026-th10"
        ad_token = "admin-secret-token-2026-th10-ok"
        rule = RuleEngine()
        service = IntegratedHubService(
            db=db_path, backup_dir=backup_dir, log=decision_path, policy=rule
        )
        stub = StubMqttClient()
        service.client = stub
        service.ready = True

        audit_logger = build_audit_logger(audit_path)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(audit_logger))
        server.tokens = {"operator": token_digest(op_token), "admin": token_digest(ad_token)}
        server.service = service
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            # 3. Kiểm static Dashboard UI
            for asset in ("/", "/login.html", "/dashboard.js", "/twin3d.js"):
                with urlopen(base + asset, timeout=5) as resp:
                    assert resp.status == 200, f"Asset {asset} failed"

            # 4. Kiểm TH8 RBAC: 401 -> 200 operator -> 403 operator -> 200 admin
            code, _ = http_json(base, "GET", "/api/telemetry")
            assert code == 401, f"Expected 401 without token, got {code}"

            code, who = http_json(base, "GET", "/api/whoami", token=op_token)
            assert code == 200 and who["role"] == "operator"

            code, tel1 = http_json(base, "GET", "/api/telemetry?device=node01", token=op_token)
            assert code == 200 and tel1["availability"] == "fresh" and tel1["temp"] == 29.5
            assert tel1["rain_valid"] is True and tel1["rain"] == 0 and tel1["rain_pct"] == 0

            code, tel2 = http_json(base, "GET", "/api/telemetry?device=node02", token=op_token)
            assert code == 200 and tel2["device_id"] == "node02" and tel2["temp"] == 28.8

            demo = "/api/aiot/demo?device=node01"
            assert http_json(base, "GET", demo)[0] == 401
            assert http_json(base, "GET", demo + "x", token=ad_token)[0] == 400
            code, trial = http_json(base, "GET", demo, token=op_token)
            assert code == 200 and trial["simulated"] and trial["live_base"]
            assert trial["temps"] == [29.5, 36.0, 29.5]
            assert [r["status"] for r in trial["results"]] == ["warming", "alert", "normal"]
            assert trial["results"][1]["forest_alert"] and not stub.published
            code, history = http_json(base, "GET", "/api/history?minutes=15&device=node01", token=op_token)
            assert code == 200 and len(history["samples"]) == 1
            row = history["samples"][0]
            assert (row["boot_id"], row["seq"], row["aiot"]["status"]) == ("boot0001", 1, "warming")

            code, _ = http_json(base, "PUT", "/api/mode", token=op_token, body={"mode": "auto"})
            assert code == 403, f"Operator must get 403 on PUT /api/mode, got {code}"

            code, _ = http_json(base, "POST", "/api/thresholds", token=op_token, body={"start_temp": 33, "stop_temp": 30})
            assert code == 403, f"Operator must get 403 on POST /api/thresholds, got {code}"

            code, _ = http_json(base, "POST", "/api/backup", token=op_token, body={})
            assert code == 403, f"Operator must get 403 on POST /api/backup, got {code}"

            # 5. Kiểm TH6 CMD -> pending -> ACK confirmed (kèm đổi giới hạn chạy an toàn 3..300s)
            code, lim_cmd = http_json(base, "POST", "/api/commands", token=op_token, body={"cmd": "SET_LIMIT", "run_limit_sec": 45})
            assert code == 202 and lim_cmd["status"] == "pending" and lim_cmd["run_limit_sec"] == 45.0
            code, duty_cmd = http_json(base, "POST", "/api/commands", token=op_token, body={"cmd": "SET_DUTY", "duty_pct": 50})
            assert code == 202 and duty_cmd["status"] == "pending" and duty_cmd["duty_pct"] == 50
            code, rest_cmd = http_json(base, "POST", "/api/commands", token=op_token, body={"cmd": "SET_REST", "rest_sec": 8})
            assert code == 202 and rest_cmd["status"] == "pending" and rest_cmd["rest_sec"] == 8.0
            code, st_lim = http_json(base, "GET", "/api/state", token=op_token)
            assert code == 200 and st_lim["safety"]["run_limit_sec"] == 45.0 and st_lim["safety"]["pump_duty_pct"] == 50 and st_lim["safety"]["pump_rest_sec"] == 8.0

            code, cmd = http_json(base, "POST", "/api/commands", token=op_token, body={"cmd": "START"})
            assert code == 202 and cmd["status"] == "pending" and "cmd_id" in cmd and cmd["run_limit_sec"] == 45.0 and cmd["duty_pct"] == 50
            assert stub.published[-1][0] == "sv23110186/node01/cmd"

            ack_msg = SimpleNamespace(
                topic="sv23110186/node01/ack",
                retain=False,
                payload=json.dumps({
                    "device_id": "node01",
                    "cmd_id": cmd["cmd_id"],
                    "result": "executed",
                    "reason": "start",
                    "state": "RUNNING",
                }).encode(),
            )
            service._on_ack(stub, None, ack_msg)
            code, verified = http_json(base, "GET", f"/api/commands/{cmd['cmd_id']}", token=op_token)
            assert code == 200 and verified["status"] == "confirmed"

            # 6. Kiểm TH7 Admin đổi chế độ auto & ngưỡng hysteresis
            code, st = http_json(base, "PUT", "/api/mode", token=ad_token, body={"mode": "auto"})
            assert code == 200 and st["mode"] == "auto"

            code, st = http_json(base, "POST", "/api/thresholds", token=ad_token, body={"start_temp": 33.0, "stop_temp": 30.5})
            assert code == 200 and st["thresholds"]["start_temp"] == 33.0 and st["thresholds"]["stop_temp"] == 30.5

            # Operator gửi START khi đang auto phải bị từ chối mode_conflict
            code, conflict = http_json(base, "POST", "/api/commands", token=op_token, body={"cmd": "START"})
            assert code == 409 and conflict["reason"] == "mode_conflict"

            # 7. Kiểm TH9 Admin sao lưu SQLite WAL & kiểm toàn vẹn
            code, bk = http_json(base, "POST", "/api/backup", token=ad_token, body={})
            assert code == 200 and bk["integrity"] == "ok" and bk["rows"] == 2 and len(bk["sha256"]) == 64

            # Kiểm tra audit log có đầy đủ bản ghi 401, 403, 200
            audit_lines = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines()]
            statuses = {row["status"] for row in audit_lines}
            assert {401, 403, 200, 202, 409}.issubset(statuses), f"Missing statuses in audit: {statuses}"

            print(json.dumps({
                "mode": "software_e2e_verification",
                "passed": True,
                "checked": [
                    "dashboard_assets_200",
                    "th5_sqlite_wal_multi_node_dedup",
                    "aiot_history_and_isolated_simulation",
                    "th8_rbac_401_403_200_and_audit_log",
                    "th6_cmd_id_pending_to_confirmed_ack",
                    "th7_admin_mode_thresholds_and_mode_conflict",
                    "th9_online_backup_integrity_sha256",
                ],
                "audit_entries": len(audit_lines),
                "backup": bk,
            }, ensure_ascii=False, indent=2))
        finally:
            server.shutdown()
            server.server_close()
            for h in list(audit_logger.handlers):
                h.close()
                audit_logger.removeHandler(h)


if __name__ == "__main__":
    run_verification()
