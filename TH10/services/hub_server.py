"""Máy chủ trung tâm TH10: tích hợp Dashboard 3D, điều khiển có ACK (TH6), luật (TH7), RBAC/HTTPS (TH8) và sao lưu SQLite (TH9)."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
from http import HTTPStatus
from http.server import ThreadingHTTPServer
import json
import logging
import os
import sqlite3
from pathlib import Path
import ssl
import sys
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[2]
TH10_DIR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / lab) for lab in ("TH10", "TH5", "TH6", "TH7", "TH8", "TH9")]

from access_api import JsonAccessHandler, command_route, token_digest  # noqa: E402
from api.server import ACK_TIMEOUT_SEC, COMMAND_TTL_MS, DISPLAY_STALE_MS, HISTORY_MINUTES, CommandService, read_history, read_latest  # noqa: E402
from backup_restore import export_database  # noqa: E402
from extension.detector import analyze  # noqa: E402
from services.irrigation import IrrigationPolicy  # noqa: E402
from th5_common import connect_db  # noqa: E402

DASHBOARD_DIR = TH10_DIR / "dashboard"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/login.html": ("login.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/twin3d.js": ("twin3d.js", "text/javascript; charset=utf-8"),
}
ALLOWED_DEVICES = ("node01", "node02")

OPERATOR_PERMISSIONS = frozenset({
    "whoami", "telemetry.read", "history.read", "aiot.demo", "state.read", "command.read", "command.send",
    "schedule.read",
})
PERMISSIONS = {
    "operator": OPERATOR_PERMISSIONS,
    "admin": OPERATOR_PERMISSIONS | {"mode.write", "thresholds.write", "backup.run", "schedule.write"},
}
ROUTES = {
    ("GET", "/api/whoami"): "whoami",
    ("GET", "/api/telemetry"): "telemetry.read",
    ("GET", "/api/history"): "history.read",
    ("GET", "/api/aiot/demo"): "aiot.demo",
    ("GET", "/api/state"): "state.read",
    ("GET", "/api/commands"): "command.read",
    ("GET", "/api/commands/{id}"): "command.read",
    ("POST", "/api/commands"): "command.send",
    ("PUT", "/api/mode"): "mode.write",
    ("POST", "/api/mode"): "mode.write",
    ("POST", "/api/thresholds"): "thresholds.write",
    ("POST", "/api/backup"): "backup.run",
    ("GET", "/api/schedules"): "schedule.read",
    ("POST", "/api/schedules"): "schedule.write",
}


def read_secret(names: tuple[str, ...], min_length: int = 1) -> str:
    for name in names:
        val = os.environ.get(name, "")
        if len(val) >= min_length and not val.isspace():
            return val
    raise ValueError(f"Đặt biến môi trường {' / '.join(names)} (tối thiểu {min_length} ký tự)")


class IntegratedHubService(CommandService):
    def __init__(self, *, topic_root="sv23110186", devices=ALLOWED_DEVICES,
                 backup_dir=TH10_DIR / "backups", **kwargs):
        self.topic_root = topic_root
        self.devices = tuple(devices)
        self.backup_dir = Path(backup_dir)
        self.node_status = {}
        self.last_backup = None
        self._ack_sub_mid = None
        kwargs.setdefault("db", TH10_DIR / "data" / "greenhouse.db")
        if kwargs.get("policy") is None:
            kwargs["policy"] = IrrigationPolicy(kwargs["db"])
        super().__init__(topic_prefix=f"{topic_root}/node01", **kwargs)
        self.status_topics = {f"{topic_root}/{d}/status": d for d in self.devices if d != "node01"}

    def _on_connect(self, client, userdata, flags, reason, properties):
        with self.lock:
            self.ready = False
            self._ack_sub_mid = None
        if not reason.is_failure:
            rc, mid = client.subscribe(self.ack_topic, qos=1)
            if rc == 0:
                with self.lock:
                    self._ack_sub_mid = mid
            for topic in self.status_topics:
                client.subscribe(topic, qos=1)
        else:
            self.audit("mqtt_connect_rejected", reason=str(reason))

    def _on_subscribe(self, client, userdata, mid, reasons, properties):
        with self.lock:
            if mid == self._ack_sub_mid:
                self.ready = bool(reasons) and all(not r.is_failure for r in reasons)

    def _on_ack(self, client, userdata, message):
        if message.topic in self.status_topics:
            dev = self.status_topics[message.topic]
            try:
                parsed = json.loads(message.payload)
            except (ValueError, UnicodeError):
                parsed = {}
            if isinstance(parsed, dict):
                with self.lock:
                    self.node_status[dev] = {
                        "online": bool(parsed.get("online")),
                        "reason": parsed.get("reason"),
                        "retained": bool(message.retain),
                        "updated_at_ms": int(datetime.now(timezone.utc).timestamp() * 1000),
                    }
            return
        super()._on_ack(client, userdata, message)

    def latest_for(self, device="node01"):
        if device not in self.devices:
            raise ValueError(f"Thiết bị không hợp lệ: {device}")
        return read_latest(self.db, device, include_mqtt_payload=True)

    def history_for(self, device="node01", minutes=30):
        if device not in self.devices:
            raise ValueError(f"Thiết bị không hợp lệ: {device}")
        # Dùng thêm 2 phút trước cửa sổ để khởi tạo EWMA, chỉ trả khoảng đã chọn.
        history = read_history(self.db, device, minutes + 2)
        history["start_ms"] = history["end_ms"] - minutes * 60_000
        rows = history["samples"]
        for row, result in zip(rows, analyze(rows), strict=True):
            row["aiot"] = result
        history["samples"] = [r for r in rows if r["ts"] >= history["start_ms"]]
        if rows and not history["samples"]:
            history["availability"] = "empty"
        return history

    def simulate_spike(self, device):
        latest = self.latest_for(device)
        live = (latest["availability"] == "fresh" and latest["temp_valid"]
                and 0 <= latest["temp"] <= 60 - 6.5)
        base = latest["temp"] if live else 27.0
        temps = [base, round(base + 6.5, 2), base]
        rows = [dict(ts=i * 3000, boot_id="demo", seq=i, temp=t, temp_valid=True)
                for i, t in enumerate(temps, 1)]
        return {"simulated": True, "live_base": live, "temps": temps, "results": analyze(rows)}

    def snapshot(self):
        state = super().snapshot()
        with self.lock:
            state.update(
                devices=list(self.devices),
                node_status=dict(self.node_status),
                last_backup=dict(self.last_backup) if self.last_backup else None,
                topics={
                    "telemetry": f"{self.topic_root}/node01/telemetry",
                    "node02_telemetry": f"{self.topic_root}/node02/telemetry",
                    "command": self.command_topic,
                    "ack": self.ack_topic,
                    "node02_status": f"{self.topic_root}/node02/status",
                },
                safety={
                    "command_ttl_ms": COMMAND_TTL_MS,
                    "ack_timeout_sec": ACK_TIMEOUT_SEC,
                    "stale_ms": DISPLAY_STALE_MS,
                    "run_limit_sec": self.policy.run_limit_sec if self.policy is not None else self.run_limit_sec,
                    "pump_duty_pct": self.pump_duty_pct,
                    "pump_rest_sec": self.pump_rest_sec,
                },
            )
            return state

    def schedules(self, body=None):
        with self.lock:
            if not isinstance(self.policy, IrrigationPolicy):
                raise ValueError("Bộ lập lịch tưới chưa được bật")
            if body is not None:
                return self.policy.store.mutate(body, self.policy.clock())
            return self.policy.store.snapshot()

    def run_backup(self):
        if not self.db.is_file():
            raise ValueError("Chưa có cơ sở dữ liệu SQLite để sao lưu")
        vn_tz = timezone(timedelta(hours=7))
        stamp = datetime.now(vn_tz).strftime("%Y%m%dT%H%M%S_%f+0700")
        target = (self.backup_dir / f"greenhouse_{stamp}.db").resolve()
        with closing(connect_db(self.db, initialize=False)) as src:
            src.execute("BEGIN")
            expected_rows = src.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
            export_database(src, target)

        with closing(connect_db(target, initialize=False)) as bak:
            chk = [r[0] for r in bak.execute("PRAGMA integrity_check")]
            restored_rows = bak.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
            if chk != ["ok"] or restored_rows != expected_rows:
                target.unlink(missing_ok=True)
                raise ValueError("Kiểm tra toàn vẹn bản sao lưu thất bại")

        info = {
            "time": datetime.now(vn_tz).isoformat(timespec="milliseconds"),
            "file": target.name,
            "rows": restored_rows,
            "integrity": "ok",
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        }
        with self.lock:
            self.last_backup = info
        self.audit("db_backup_verified", **info)
        return info


def make_handler(audit_logger):
    class HubHandler(JsonAccessHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path in STATIC_FILES:
                fname, ctype = STATIC_FILES[url.path]
                payload = (DASHBOARD_DIR / fname).read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.dispatch(url)

        def dispatch(self, url):
            path, cid = command_route(self.command, url.path)
            perm = ROUTES.get((self.command, path))
            role = self.role()
            if perm is None:
                code, res = 404, {"error": "route_not_found"}
            elif role is None:
                code, res = 401, {"error": "authentication_required", "reason": "invalid_token"}
            elif perm not in PERMISSIONS[role]:
                code, res = 403, {"error": "forbidden", "reason": "forbidden", "role": role}
            else:
                try:
                    code, res = self.execute(perm, url, role, cid)
                except ValueError as exc:
                    code, res = 400, {"error": "invalid_request", "detail": str(exc)}
                except sqlite3.Error:
                    logging.exception("Lỗi truy cập SQLite")
                    code, res = 503, {"error": "database_unavailable"}

            audit_logger.info(json.dumps({
                "time": datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds"),
                "peer": self.client_address[0],
                "method": self.command,
                "path": url.path,
                "role": role or "unauthenticated",
                "action": perm or "unknown",
                "status": code,
                "cmd_id": res.get("cmd_id", cid) if isinstance(res, dict) else cid,
            }, ensure_ascii=True))
            self.response(code, res)

        def execute(self, perm, url, role, cid):
            svc = self.server.service
            q = parse_qs(url.query, keep_blank_values=True)
            dev = q.get("device", ["node01"])[0]
            if perm == "whoami":
                return 200, {"role": role, "permissions": sorted(PERMISSIONS[role])}
            if perm == "telemetry.read":
                return 200, svc.latest_for(dev)
            if perm == "history.read":
                mins = q.get("minutes", ["30"])[0]
                if mins not in HISTORY_MINUTES:
                    raise ValueError("minutes phải thuộc 15, 30, 60")
                return 200, svc.history_for(dev, int(mins))
            if perm == "aiot.demo":
                return 200, svc.simulate_spike(dev)
            if perm == "state.read":
                st = svc.snapshot()
                st["role"] = role
                return 200, st
            if perm == "command.read":
                if cid is None:
                    return 200, {"commands": svc.list_commands()}
                rec = svc.get_command(cid)
                return (200, rec) if rec else (404, {"error": "unknown_command"})
            if perm == "command.send":
                b = self.read_json_body()
                rec = svc.send_command(
                    b.get("cmd"),
                    run_limit_sec=b.get("run_limit_sec"),
                    duty_pct=b.get("duty_pct"),
                    rest_sec=b.get("rest_sec"),
                )
                return (202 if rec["status"] == "pending" else 409), rec
            if perm == "mode.write":
                return 200, svc.change_mode(self.read_json_body().get("mode"))
            if perm == "thresholds.write":
                b = self.read_json_body()
                return 200, svc.change_thresholds(b.get("start_temp"), b.get("stop_temp"), run_limit_sec=b.get("run_limit_sec"))
            if perm == "schedule.read":
                return 200, svc.schedules()
            if perm == "schedule.write":
                return 200, svc.schedules(self.read_json_body())
            return 200, svc.run_backup()

    return HubHandler


def build_audit_logger(path: Path) -> logging.Logger:
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"th10.audit.{id(path)}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(logging.FileHandler(path, encoding="utf-8"))
    return logger


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--insecure-http", action="store_true")
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=8883)
    parser.add_argument("--mqtt-ca", type=Path)
    parser.add_argument("--mqtt-user", default="control-service")
    parser.add_argument("--db", type=Path, default=TH10_DIR / "data" / "greenhouse.db")
    parser.add_argument("--backup-dir", type=Path, default=TH10_DIR / "backups")
    parser.add_argument("--audit", type=Path, default=TH10_DIR / "logs" / "access.jsonl")
    parser.add_argument("--decision-log", type=Path, default=TH10_DIR / "logs" / "decisions.jsonl")
    parser.add_argument("--topic-root", default="sv23110186")
    args = parser.parse_args(argv)

    if not args.insecure_http and (not args.cert or not args.key):
        parser.error("Cần truyền --cert và --key cho HTTPS (hoặc --insecure-http khi thử cục bộ)")

    try:
        op = read_secret(("TH10_OPERATOR_TOKEN", "TH8_OPERATOR_TOKEN"), 24)
        ad = read_secret(("TH10_ADMIN_TOKEN", "TH8_ADMIN_TOKEN"), 24)
        if op == ad:
            raise ValueError("Token operator và admin phải khác nhau")
        mqtt_pw = os.environ.get("TH10_CONTROL_PASSWORD") or os.environ.get("TH8_MQTT_PASSWORD") or os.environ.get("TH6_MQTT_PASSWORD")

        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        audit_logger = build_audit_logger(args.audit)
        rule = IrrigationPolicy(args.db)
        rule.run_limit_sec = 30.0
        svc = IntegratedHubService(
            host=args.mqtt_host, port=args.mqtt_port, username=args.mqtt_user,
            password=mqtt_pw, ca=args.mqtt_ca, db=args.db, device="node01",
            topic_root=args.topic_root, log=args.decision_log, policy=rule,
            backup_dir=args.backup_dir,
        )
        with ThreadingHTTPServer((args.bind, args.port), make_handler(audit_logger)) as srv:
            srv.tokens = {"operator": token_digest(op), "admin": token_digest(ad)}
            srv.service = svc
            scheme = "http"
            if not args.insecure_http:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(args.cert, args.key)
                srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
                scheme = "https"
            svc.start()
            print(f"TH10 Integrated Hub listening on {scheme}://{args.bind}:{args.port}/", flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                svc.close()
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
