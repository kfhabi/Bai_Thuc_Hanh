"""Máy chủ HTTPS phân quyền RBAC 2 vai (operator / admin) và ghi Audit Log JSONL (TH08)."""

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import ssl
import sys
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "TH6"), str(REPO / "TH7")]
from api.server import DASHBOARD, DASHBOARD_FILES, HISTORY_MINUTES, CommandService, read_history  # noqa: E402
from rule.rule_engine import RuleEngine  # noqa: E402

OPERATOR_PERMISSIONS = frozenset({
    "telemetry.read", "history.read", "state.read", "command.read", "command.send",
})
PERMISSIONS = {
    "operator": OPERATOR_PERMISSIONS,
    "admin": OPERATOR_PERMISSIONS | {"mode.write", "thresholds.write"},
}
ROUTES = {
    ("GET", "/api/telemetry"): "telemetry.read",
    ("GET", "/api/history"): "history.read",
    ("GET", "/api/state"): "state.read",
    ("GET", "/api/commands"): "command.read",
    ("GET", "/api/commands/{id}"): "command.read",
    ("POST", "/api/commands"): "command.send",
    ("PUT", "/api/mode"): "mode.write",
    ("POST", "/api/mode"): "mode.write",
    ("POST", "/api/thresholds"): "thresholds.write",
}
AUDIT = logging.getLogger("th8.audit")


def secret(name: str, min_length: int = 1) -> str:
    val = os.environ.get(name, "")
    if len(val) < min_length or val.isspace():
        raise ValueError(f"Cần đặt biến môi trường {name} (tối thiểu {min_length} ký tự)")
    return val


def token_digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def command_route(method: str, path: str):
    prefix = "/api/commands/"
    if method == "GET" and path.startswith(prefix):
        cid = path.removeprefix(prefix)
        try:
            UUID(cid)
            return "/api/commands/{id}", cid
        except ValueError:
            return path, None
    return path, None


class JsonAccessHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, fmt, *args):
        pass  # Không ghi header Authorization vào stdout log mặc định.

    def response(self, code: int, result: dict):
        data = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if code == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(data)

    def read_json_body(self) -> dict:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type phải là application/json")
        length = int(self.headers.get("Content-Length", "0"))
        if not (1 <= length <= 1024):
            raise ValueError("Độ dài JSON body không hợp lệ")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("Body phải là JSON object")
        return body

    def role(self) -> str | None:
        scheme, _, val = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not val:
            return None
        digest = token_digest(val)
        return next((r for r, exp in self.server.tokens.items() if hmac.compare_digest(digest, exp)), None)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in DASHBOARD_FILES:
            fname, ctype = DASHBOARD_FILES[url.path]
            payload = (DASHBOARD / fname).read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.dispatch(url)

    def do_POST(self):
        self.dispatch(urlsplit(self.path))

    do_PUT = do_POST


class Handler(JsonAccessHandler):
    def dispatch(self, url):
        path, cid = command_route(self.command, url.path)
        perm = ROUTES.get((self.command, path))
        role = self.role()
        if perm is None:
            code, res = 404, {"error": "route_not_found"}
        elif role is None:
            code, res = 401, {"error": "authentication_required"}
        elif perm not in PERMISSIONS[role]:
            code, res = 403, {"error": "forbidden"}
        else:
            try:
                code, res = self.execute(perm, url, cid)
            except ValueError as exc:
                code, res = 400, {"error": str(exc)}

        AUDIT.info(json.dumps({
            "time": datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds"),
            "peer": self.client_address[0],
            "role": role or "unauthenticated",
            "action": perm or "unknown",
            "status": code,
            "cmd_id": res.get("cmd_id", cid) if isinstance(res, dict) else cid,
        }, ensure_ascii=True))
        self.response(code, res)

    def execute(self, perm: str, url, cid: str | None):
        svc = self.server.service
        if perm == "telemetry.read":
            return 200, svc.latest_sample(include_mqtt_payload=True)
        if perm == "history.read":
            mins = parse_qs(url.query).get("minutes", ["30"])[0]
            if mins not in HISTORY_MINUTES:
                raise ValueError("minutes phải thuộc 15, 30, 60")
            return 200, read_history(svc.db, svc.device, int(mins))
        if perm == "state.read":
            return 200, svc.snapshot()
        if perm == "command.read":
            if cid is None:
                return 200, {"commands": svc.list_commands()}
            rec = svc.get_command(cid)
            return (200, rec) if rec else (404, {"error": "unknown_command"})
        body = self.read_json_body()
        if perm == "command.send":
            res = svc.send_command(body.get("cmd"))
            return (202 if res["status"] == "pending" else 409), res
        if perm == "mode.write":
            return 200, svc.change_mode(body.get("mode"))
        return 200, svc.change_thresholds(body.get("start_temp"), body.get("stop_temp"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mqtt-host", required=True)
    parser.add_argument("--mqtt-port", type=int, default=8883)
    parser.add_argument("--mqtt-ca", type=Path, required=True)
    parser.add_argument("--db", type=Path, default=REPO / "TH5" / "data" / "telemetry.db")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--audit", type=Path, default=Path("logs/access.jsonl"))
    args = parser.parse_args()

    try:
        op = secret("TH8_OPERATOR_TOKEN", 24)
        ad = secret("TH8_ADMIN_TOKEN", 24)
        if op == ad:
            raise ValueError("Token operator và admin phải khác nhau")
        mqtt_pw = secret("TH8_MQTT_PASSWORD")

        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(args.cert, args.key)

        args.audit.parent.mkdir(parents=True, exist_ok=True)
        AUDIT.addHandler(logging.FileHandler(args.audit, encoding="utf-8"))
        AUDIT.setLevel(logging.INFO)
        AUDIT.propagate = False

        svc = CommandService(
            host=args.mqtt_host, port=args.mqtt_port, username="control-service",
            password=mqtt_pw, ca=args.mqtt_ca, db=args.db, policy=RuleEngine(),
            log=args.audit.with_name(args.audit.stem + "-commands.jsonl"),
        )
        with ThreadingHTTPServer((args.bind, args.port), Handler) as srv:
            srv.tokens = {"operator": token_digest(op), "admin": token_digest(ad)}
            srv.service = svc
            srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
            svc.start()
            print(f"HTTPS RBAC API & Dashboard listening on https://{args.bind}:{args.port}", flush=True)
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
