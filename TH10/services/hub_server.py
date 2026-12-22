"""Máy chủ trung tâm TH10: tích hợp Dashboard web, điều khiển có ACK (TH6), luật (TH7), RBAC/HTTPS (TH8) và sao lưu SQLite (TH9)."""

import argparse
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import hashlib
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
import ssl
import sys
from threading import Thread
import webbrowser
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[2]
TH10_DIR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / lab) for lab in ("TH10", "TH5", "TH6", "TH7", "TH8", "TH9")]

from access_api import JsonAccessHandler, command_route, token_digest  # noqa: E402
from api.server import ACK_TIMEOUT_SEC, COMMAND_TTL_MS, DISPLAY_STALE_MS, HISTORY_MINUTES, CommandService, read_history, read_latest  # noqa: E402
from backup_restore import export_database  # noqa: E402
from extension.detector import analyze  # noqa: E402
from services.irrigation import IrrigationPolicy  # noqa: E402
from services.broker_discovery import announce_broker  # noqa: E402
from services.web_accounts import AccountError, COOKIE_NAME, SESSION_SECONDS, load_browser_auth  # noqa: E402
from th5_common import connect_db  # noqa: E402

DASHBOARD_DIR = TH10_DIR / "dashboard"
CA_CERT_FILE = TH10_DIR / "broker" / "private" / "ca.crt"
CLIENT_PLATFORM_RE = re.compile(r"^[a-zA-Z0-9._-]{1,32}$")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/login.html": ("login.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/mobile.html": ("mobile.html", "text/html; charset=utf-8"),
    "/mobile.js": ("mobile.js", "text/javascript; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}
ALLOWED_DEVICES = ("node01", "node02")

OPERATOR_PERMISSIONS = frozenset({
    "whoami", "telemetry.read", "history.read", "aiot.demo", "state.read", "command.read", "command.send",
    "schedule.read",
})
PERMISSIONS = {
    "operator": OPERATOR_PERMISSIONS,
    "admin": OPERATOR_PERMISSIONS | {"mode.write", "thresholds.write", "backup.run", "schedule.write",
                                    "accounts.read", "accounts.write"},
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
    ("GET", "/api/accounts"): "accounts.read",
    ("POST", "/api/accounts"): "accounts.write",
    ("PUT", "/api/accounts/{id}"): "accounts.write",
    ("DELETE", "/api/accounts/{id}"): "accounts.write",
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
        def session_token(self):
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else None
            except CookieError:
                return None

        def principal(self):
            # An explicit API credential takes precedence over a browser cookie.
            if self.headers.get("Authorization") is not None:
                role = super().role()
                return {"role": role, "username": role, "id": None} if role else None
            auth = getattr(self.server, "browser_auth", None)
            return auth.principal(self.session_token()) if auth else None

        def role(self):
            principal = self.principal()
            return principal["role"] if principal else None

        def whoami(self, principal):
            return {
                "role": principal["role"],
                "username": principal["username"],
                "permissions": sorted(PERMISSIONS[principal["role"]]),
                "client": self.client_platform(),
            }

        def same_origin_write(self):
            origin = self.headers.get("Origin")
            scheme = "https" if isinstance(self.connection, ssl.SSLSocket) else "http"
            if origin and origin != f"{scheme}://{self.headers.get('Host', '')}":
                return False
            if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                return False
            # Cross-origin form submissions cannot set this header or send application/json.
            return (self.headers.get_content_type() == "application/json"
                    or bool(self.headers.get("X-Client-Platform")))

        def set_session_cookie(self, token=None):
            cookie = SimpleCookie()
            cookie[COOKIE_NAME] = token or ""
            cookie[COOKIE_NAME]["path"] = "/"
            cookie[COOKIE_NAME]["httponly"] = True
            cookie[COOKIE_NAME]["samesite"] = "Strict"
            cookie[COOKIE_NAME]["max-age"] = SESSION_SECONDS if token else 0
            if isinstance(self.connection, ssl.SSLSocket):
                cookie[COOKIE_NAME]["secure"] = True
            self.session_cookie = cookie[COOKIE_NAME].OutputString()

        def end_headers(self):
            if getattr(self.server, "field_launch", False):
                self.send_header("X-TH10-Profile", "greenhouse-mqtt")
            if getattr(self, "session_cookie", None):
                self.send_header("Set-Cookie", self.session_cookie)
                self.session_cookie = None
            super().end_headers()

        def browser_login(self):
            auth = getattr(self.server, "browser_auth", None)
            if auth is None:
                return 503, {"error": "web_unavailable", "detail": "Chưa cấu hình tài khoản web."}, None
            try:
                body = self.read_json_body()
            except ValueError:
                return 400, {"error": "invalid_request", "detail": "Yêu cầu đăng nhập không hợp lệ."}, None
            result = auth.login(body.get("username"), body.get("password"), self.client_address[0])
            if result is None:
                return 401, {"error": "invalid_credentials", "detail": "Tên tài khoản hoặc mật khẩu không đúng."}, None
            token, principal = result
            auth.logout(self.session_token())
            self.set_session_cookie(token)
            return 200, self.whoami(principal), principal

        def browser_logout(self):
            auth = getattr(self.server, "browser_auth", None)
            principal = self.principal()
            if auth:
                auth.logout(self.session_token())
            self.set_session_cookie()
            return 200, {"logged_out": True}, principal

        def client_platform(self) -> str:
            raw = (self.headers.get("X-Client-Platform") or "").strip()
            return raw if CLIENT_PLATFORM_RE.fullmatch(raw) else "web-or-api"

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/ca.crt" and CA_CERT_FILE.is_file():
                payload = CA_CERT_FILE.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/x-x509-ca-cert")
                self.send_header("Content-Disposition", 'attachment; filename="th10-greenhouse-ca.crt"')
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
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

        def do_DELETE(self):
            self.dispatch(urlsplit(self.path))

        def dispatch(self, url):
            path, cid = command_route(self.command, url.path)
            account_match = re.fullmatch(r"/api/accounts/([1-9][0-9]{0,17})", path)
            account_id = int(account_match.group(1)) if account_match else None
            if account_match:
                path = "/api/accounts/{id}"
            perm = ROUTES.get((self.command, path))
            principal = None
            client_tag = self.client_platform()
            try:
                if self.command == "POST" and path in {"/api/login", "/api/logout"}:
                    perm = "login" if path == "/api/login" else "logout"
                    if not self.same_origin_write():
                        code, res = 403, {"error": "forbidden_origin"}
                    elif perm == "login":
                        code, res, principal = self.browser_login()
                    else:
                        code, res, principal = self.browser_logout()
                else:
                    principal = self.principal()
                    role = principal["role"] if principal else None
                    if perm is None:
                        code, res = 404, {"error": "route_not_found"}
                    elif role is None:
                        code, res = 401, {"error": "authentication_required", "reason": "invalid_token"}
                    elif perm not in PERMISSIONS[role]:
                        code, res = 403, {"error": "forbidden", "reason": "forbidden", "role": role}
                    elif (self.command != "GET" and self.headers.get("Authorization") is None
                          and not self.same_origin_write()):
                        code, res = 403, {"error": "forbidden_origin"}
                    else:
                        code, res = self.execute(perm, url, principal, cid, account_id)
            except AccountError as exc:
                code, res = exc.status, {"error": exc.error, "detail": str(exc)}
            except ValueError as exc:
                code, res = 400, {"error": "invalid_request", "detail": str(exc)}
            except sqlite3.Error:
                logging.exception("Lỗi truy cập SQLite")
                code, res = 503, {"error": "database_unavailable"}

            audit_logger.info(json.dumps({
                "time": datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds"),
                "peer": self.client_address[0],
                "client": client_tag,
                "method": self.command,
                "path": url.path,
                "role": principal["role"] if principal else "unauthenticated",
                "username": principal["username"] if principal else None,
                "account_id": principal["id"] if principal else None,
                "target_account_id": res["account"]["id"] if perm == "accounts.write" and code == 201 else account_id,
                "action": perm or "unknown",
                "status": code,
                "cmd_id": res.get("cmd_id", cid) if isinstance(res, dict) else cid,
            }, ensure_ascii=True))
            self.response(code, res)

        def execute(self, perm, url, principal, cid, account_id):
            svc = self.server.service
            role = principal["role"]
            q = parse_qs(url.query, keep_blank_values=True)
            dev = q.get("device", ["node01"])[0]
            if perm == "whoami":
                return 200, self.whoami(principal)
            if perm in {"accounts.read", "accounts.write"}:
                auth = getattr(self.server, "browser_auth", None)
                if auth is None:
                    return 503, {"error": "web_unavailable", "detail": "Chưa cấu hình tài khoản web."}
                if perm == "accounts.read":
                    return 200, {"accounts": auth.accounts.list()}
                if self.command == "POST":
                    return 201, {"account": auth.accounts.create(self.read_json_body())}
                if self.command == "PUT":
                    return 200, {"account": auth.accounts.update(account_id, self.read_json_body())}
                auth.accounts.delete(account_id)
                return 200, {"id": account_id, "deleted": True}
            if perm == "telemetry.read":
                return 200, {**svc.latest_for(dev), "data_source": getattr(self.server, "data_source", "unknown")}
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


def enable_https(server, cert, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)


@contextmanager
def tunnel_origin(primary, port, cert, key):
    # Both listeners share a single controller, MQTT subscription and browser session store.
    with ThreadingHTTPServer(("127.0.0.1", port), primary.RequestHandlerClass) as origin:
        origin.tokens = primary.tokens
        origin.browser_auth = primary.browser_auth
        origin.service = primary.service
        origin.data_source = primary.data_source
        origin.field_launch = primary.field_launch
        enable_https(origin, cert, key)
        worker = Thread(target=origin.serve_forever, name="tunnel-https", daemon=True)
        worker.start()
        try:
            yield
        finally:
            origin.shutdown()
            worker.join()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--tunnel-https-port", type=int, help="Additional HTTPS listener on loopback for Cloudflare")
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--insecure-http", action="store_true")
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=8883)
    parser.add_argument("--mqtt-ca", type=Path)
    parser.add_argument("--greenhouse-wifi", metavar="IPV4", help="Announce the broker via this Wi-Fi interface")
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--mqtt-user", default="control-service")
    parser.add_argument("--db", type=Path, default=TH10_DIR / "data" / "greenhouse.db")
    parser.add_argument("--accounts-db", type=Path, default=TH10_DIR / "data" / "accounts.db")
    parser.add_argument("--backup-dir", type=Path, default=TH10_DIR / "backups")
    parser.add_argument("--audit", type=Path, default=TH10_DIR / "logs" / "access.jsonl")
    parser.add_argument("--decision-log", type=Path, default=TH10_DIR / "logs" / "decisions.jsonl")
    parser.add_argument("--topic-root", default="sv23110186")
    args = parser.parse_args(argv)

    if (not args.insecure_http or args.tunnel_https_port) and (not args.cert or not args.key):
        parser.error("Cần truyền --cert và --key cho HTTPS (hoặc --insecure-http khi thử cục bộ)")

    try:
        op = read_secret(("TH10_OPERATOR_TOKEN", "TH8_OPERATOR_TOKEN"), 24)
        ad = read_secret(("TH10_ADMIN_TOKEN", "TH8_ADMIN_TOKEN"), 24)
        if op == ad:
            raise ValueError("Token operator và admin phải khác nhau")
        browser_auth = load_browser_auth(args.accounts_db)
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
        discovery = announce_broker(args.greenhouse_wifi, args.mqtt_port) if args.greenhouse_wifi else nullcontext()
        with ThreadingHTTPServer((args.bind, args.port), make_handler(audit_logger)) as srv, discovery:
            srv.field_launch = bool(args.greenhouse_wifi)
            srv.data_source = "mqtt"
            srv.tokens = {"operator": token_digest(op), "admin": token_digest(ad)}
            srv.browser_auth = browser_auth
            srv.service = svc
            scheme = "http"
            if not args.insecure_http:
                enable_https(srv, args.cert, args.key)
                scheme = "https"
            svc.start()
            print(f"TH10 Integrated Hub listening on {scheme}://{args.bind}:{args.port}/", flush=True)
            try:
                origin = (tunnel_origin(srv, args.tunnel_https_port, args.cert, args.key)
                          if args.tunnel_https_port else nullcontext())
                with origin:
                    if args.open_browser:
                        webbrowser.open(f"{scheme}://127.0.0.1:{args.port}/")
                    srv.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                svc.close()
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
