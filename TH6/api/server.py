"""API giám sát TH06, theo dõi vòng lệnh cmd_id <-> ACK và phục vụ Dashboard (dùng chung cho TH07-TH10)."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import os
from pathlib import Path
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import paho.mqtt.client as mqtt

BASE = Path(__file__).resolve().parents[1]
DEFAULT_DB = BASE.parent / "TH5" / "data" / "telemetry.db"
DASHBOARD = BASE / "dashboard"
DASHBOARD_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}
HISTORY_MINUTES = {"15", "30", "60"}
HISTORY_LIMIT = 2000
COMMAND_TTL_MS = 5000
ACK_TIMEOUT_SEC = 5
DISPLAY_STALE_MS = 30_000
TRACK_COMMAND_SEC = 3600


def wall_ms() -> int:
    return time.time_ns() // 1_000_000


def read_latest(db: Path, device: str, *, include_mqtt_payload: bool = False) -> dict:
    if not Path(db).is_file():
        return {"availability": "empty", "device_id": device}
    try:
        uri = Path(db).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT ts, seq, boot_id, temp, hum, temp_unit, hum_unit, "
                "temp_valid, hum_valid, rain, rain_unit, rain_valid, quality_reason, raw_json "
                "FROM telemetry WHERE device_id=? ORDER BY ts DESC, id DESC LIMIT 1",
                (device,),
            ).fetchone()
    except sqlite3.Error as exc:
        logging.warning("SQLite read error: %s", exc)
        return {"availability": "unavailable", "device_id": device}
    if row is None:
        return {"availability": "empty", "device_id": device}

    sample = dict(row)
    try:
        raw = json.loads(sample.pop("raw_json"))
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}

    now = wall_ms()
    rx_age = max(0, now - sample["ts"])
    pub_age = raw.get("sample_age_ms")
    has_pub_age = type(pub_age) is int and pub_age >= 0
    age = rx_age + pub_age if has_pub_age else rx_age

    rain_pct = raw.get("rain_pct")
    rain_adc = raw.get("rain_adc")
    sample.update(
        device_id=device,
        availability="stale" if age > DISPLAY_STALE_MS else "fresh",
        age_ms=age,
        freshness_known=True,
        state=raw.get("state"),
        temp_valid=bool(sample["temp_valid"]),
        hum_valid=bool(sample["hum_valid"]),
        rain_valid=bool(sample.get("rain_valid")),
        rain_pct=int(rain_pct) if type(rain_pct) is int and 0 <= rain_pct <= 100 else None,
        rain_adc=int(rain_adc) if type(rain_adc) is int and 0 <= rain_adc <= 1023 else None,
    )
    if include_mqtt_payload:
        sample["mqtt_payload"] = raw or None
    return sample


def read_history(db: Path, device: str, minutes: int) -> dict:
    end = wall_ms()
    start = end - minutes * 60_000
    res = {"start_ms": start, "end_ms": end, "availability": "empty", "samples": []}
    if not Path(db).is_file():
        return res
    try:
        uri = Path(db).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT ts, seq, boot_id, temp, temp_valid, hum, hum_valid, rain, rain_valid FROM telemetry "
                "WHERE device_id=? AND ts>=? AND ts<=? ORDER BY ts DESC, id DESC LIMIT ?",
                (device, start, end, HISTORY_LIMIT),
            ).fetchall()
    except sqlite3.Error:
        res["availability"] = "unavailable"
        return res
    if rows:
        res.update(availability="ready", samples=[dict(r) for r in reversed(rows)])
    return res


class CommandService:
    def __init__(self, *, host="127.0.0.1", port=1883, username=None, password=None,
                 ca=None, db=DEFAULT_DB, device="node01", topic_prefix="sv23110186/node01",
                 log=None, policy=None):
        self.host, self.port = host, port
        self.db, self.device = Path(db), device
        self.command_topic = f"{topic_prefix}/cmd"
        self.ack_topic = f"{topic_prefix}/ack"
        self.log = Path(log) if log else None
        self.policy = policy
        self.run_limit_sec = float(policy.run_limit_sec) if policy is not None else 5.0
        self.pump_duty_pct = 75
        self.pump_rest_sec = float(policy.min_gap_sec) if policy is not None else 6.0
        self.lock = threading.RLock()
        self.commands: dict[str, dict] = {}
        self.quit = threading.Event()
        self.worker = threading.Thread(target=self._tick, daemon=True)
        self.ready = False

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, clean_session=True)
        if username:
            self.client.username_pw_set(username, password)
        if ca:
            self.client.tls_set(ca_certs=str(ca))
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_subscribe = self._on_subscribe
        self.client.on_message = self._on_ack

    def start(self):
        self.client.connect_async(self.host, self.port, keepalive=20)
        self.client.loop_start()
        self.worker.start()

    def close(self):
        self.quit.set()
        if self.worker.is_alive():
            self.worker.join(timeout=2)
        self.client.disconnect()
        self.client.loop_stop()

    def audit(self, event: str, **fields):
        line = json.dumps({"time": datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds"),
                           "event": event, **fields}, ensure_ascii=False)
        with self.lock:
            logging.info("%s", line)
            if self.log:
                self.log.parent.mkdir(parents=True, exist_ok=True)
                with self.log.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")

    def _on_connect(self, cli, userdata, flags, reason, props):
        with self.lock:
            self.ready = False
        if not reason.is_failure:
            cli.subscribe(self.ack_topic, qos=1)
        else:
            self.audit("mqtt_connect_rejected", reason=str(reason))

    def _on_disconnect(self, cli, userdata, flags, reason, props):
        with self.lock:
            self.ready = False

    def _on_subscribe(self, cli, userdata, mid, reasons, props):
        with self.lock:
            self.ready = bool(reasons) and all(not r.is_failure for r in reasons)

    def _expire(self, row: dict, now: float):
        if row["status"] == "pending" and now >= row["deadline"]:
            row.update(status="expired", reason="ack_timeout")
            self.audit("ack_timeout", cmd_id=row["cmd_id"], device_id=self.device)

    @staticmethod
    def _public(row: dict) -> dict:
        return {k: v for k, v in row.items() if k != "deadline"}

    @staticmethod
    def _parse_run_limit(val) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            raise ValueError("Giới hạn chạy phải là số thực từ 3 đến 300 giây")
        lim = round(float(val), 1)
        if not (3.0 <= lim <= 300.0):
            raise ValueError("Giới hạn chạy an toàn phải từ 3 đến 300 giây")
        return lim

    @staticmethod
    def _parse_duty_pct(val) -> int:
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            raise ValueError("Công suất máy bơm phải là số từ 10 đến 100 (%)")
        pct = int(round(float(val)))
        if not (10 <= pct <= 100):
            raise ValueError("Công suất xung máy bơm phải từ 10% đến 100%")
        return pct

    @staticmethod
    def _parse_rest_sec(val) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            raise ValueError("Thời gian nghỉ phải là số thực từ 0 đến 300 giây")
        rest = round(float(val), 1)
        if not (0 <= rest <= 300):
            raise ValueError("Thời gian nghỉ an toàn phải từ 0 đến 300 giây")
        return rest

    def send_command(self, action: str, source: str = "manual", run_limit_sec=None, duty_pct=None, rest_sec=None) -> dict:
        if action == "PUMP_ON":
            action = "START"
        elif action == "PUMP_OFF":
            action = "STOP"
        allowed_actions = (
            "START", "STOP", "RESET", "SET_LIMIT", "SET_DUTY", "SET_REST",
            "STRIP_OFF", "STRIP_ON", "STRIP_BLINK",
            "BUZZER", "MELODY", "BUZZER_OFF",
        )
        if action not in allowed_actions or source not in ("auto", "manual", "schedule"):
            raise ValueError("Lệnh không hợp lệ")
        if source == "schedule" and (action not in ("START", "STOP") or (action == "START" and run_limit_sec is None)):
            raise ValueError("Lệnh lịch tưới chỉ gồm START có thời lượng hoặc STOP")
        if action == "SET_LIMIT" and run_limit_sec is None:
            raise ValueError("Cần chỉ định run_limit_sec (3..300)")
        if action == "SET_DUTY" and duty_pct is None:
            raise ValueError("Cần chỉ định duty_pct (10..100)")
        if action == "SET_REST" and rest_sec is None:
            raise ValueError("Cần chỉ định rest_sec (0..300)")
        parsed_limit = self._parse_run_limit(run_limit_sec) if run_limit_sec is not None else None
        parsed_duty = self._parse_duty_pct(duty_pct) if duty_pct is not None else None
        parsed_rest = self._parse_rest_sec(rest_sec) if rest_sec is not None else None
        with self.lock:
            schedule_mode = self.policy is not None and self.policy.mode == "schedule"
            mode_conflict = source == "manual" and self.policy is not None and (
                (action == "START" and not self.policy.allows_manual_start()) or
                (schedule_mode and action in ("SET_LIMIT", "SET_DUTY", "SET_REST"))
            )
            configure = not mode_conflict and source != "schedule" and not schedule_mode
            if parsed_limit is not None and configure:
                self.run_limit_sec = parsed_limit
                if self.policy is not None:
                    self.policy.run_limit_sec = parsed_limit
                self.audit("run_limit_changed", run_limit_sec=parsed_limit, source=source)
            if parsed_duty is not None and configure:
                self.pump_duty_pct = parsed_duty
                self.audit("pump_duty_changed", duty_pct=parsed_duty, source=source)
            if parsed_rest is not None and configure:
                self.pump_rest_sec = parsed_rest
                if self.policy is not None:
                    self.policy.min_gap_sec = parsed_rest
                self.audit("pump_rest_changed", rest_sec=parsed_rest, source=source)
            active_limit = self.policy.run_limit_sec if self.policy is not None else self.run_limit_sec
            if source == "schedule" and action == "START":
                active_limit = parsed_limit
            now = wall_ms()
            cmd_id = str(uuid4())
            msg = {"cmd_id": cmd_id, "device_id": self.device, "cmd": action, "issued_at_ms": now}
            if action in ("START", "SET_LIMIT"):
                msg["run_limit_sec"] = active_limit
            if action in ("START", "SET_DUTY"):
                msg["duty_pct"] = self.pump_duty_pct
            if action in ("START", "SET_REST"):
                msg["rest_sec"] = self.pump_rest_sec
            row = dict(msg, source=source, status="pending", reason=None,
                       late_ack=None, deadline=time.monotonic() + ACK_TIMEOUT_SEC)
            self.commands[cmd_id] = row

            if self.policy is not None and source == "manual":
                if action == "STOP":
                    self.policy.manual_stop()
                elif mode_conflict:
                    row.update(status="rejected", reason="mode_conflict")

            if row["status"] == "pending":
                if not self.ready:
                    row.update(status="rejected", reason="broker_unavailable")
                else:
                    # Gửi lệnh với retain=False để node không thực thi lại lệnh cũ khi nối lại.
                    rc = self.client.publish(self.command_topic, json.dumps(msg), qos=0, retain=False).rc
                    if rc != mqtt.MQTT_ERR_SUCCESS:
                        row.update(status="rejected", reason="publish_failed")

            if self.policy is not None and source == "manual" and action == "START" and row["status"] == "pending":
                self.policy.manual_start_sent()

            self.audit("cmd_forwarded" if row["status"] == "pending" else "cmd_rejected", **self._public(row))
            return self._public(row)

    def _on_ack(self, cli, userdata, message):
        if message.topic != self.ack_topic or message.retain:
            return
        try:
            ack = json.loads(message.payload)
        except (ValueError, UnicodeError):
            return
        if not isinstance(ack, dict) or ack.get("device_id") != self.device:
            return
        cmd_id, result = ack.get("cmd_id"), ack.get("result")
        if not isinstance(cmd_id, str) or result not in ("executed", "rejected"):
            return
        with self.lock:
            row = self.commands.get(cmd_id)
            if row is None:
                return
            self._expire(row, time.monotonic())
            details = {
                "result": result,
                "duplicate": bool(ack.get("duplicate")),
                "reason": ack.get("reason") if isinstance(ack.get("reason"), str) else None,
                "state": ack.get("state"),
                "received_at_ms": wall_ms(),
            }
            if row["status"] == "pending":
                row.update(status="confirmed" if result == "executed" else "rejected",
                           reason=details["reason"], ack=details)
                self.audit("ack_matched", **self._public(row))
            elif row["status"] == "expired" and row["late_ack"] is None:
                row["late_ack"] = details
                self.audit("ack_late", **self._public(row))

    def get_command(self, cmd_id: str) -> dict | None:
        with self.lock:
            row = self.commands.get(cmd_id)
            if row is None:
                return None
            self._expire(row, time.monotonic())
            return self._public(row)

    def list_commands(self, limit: int = 20) -> list[dict]:
        with self.lock:
            now = time.monotonic()
            for r in self.commands.values():
                self._expire(r, now)
            ordered = sorted(self.commands.values(), key=lambda x: x["issued_at_ms"], reverse=True)
            return [self._public(r) for r in ordered[:limit]]

    def latest_sample(self, *, include_mqtt_payload: bool = False) -> dict:
        return read_latest(self.db, self.device, include_mqtt_payload=include_mqtt_payload)

    def snapshot(self) -> dict:
        with self.lock:
            active_limit = self.policy.run_limit_sec if self.policy is not None else self.run_limit_sec
            state = {
                "broker_ready": self.ready,
                "automation": self.policy is not None,
                "mode": self.policy.mode if self.policy else "manual",
                "manual_start_allowed": self.policy is None or self.policy.allows_manual_start(),
                "safety": {
                    "ack_timeout_sec": ACK_TIMEOUT_SEC,
                    "stale_ms": DISPLAY_STALE_MS,
                    "run_limit_sec": active_limit,
                    "pump_duty_pct": self.pump_duty_pct,
                    "pump_rest_sec": self.pump_rest_sec,
                },
            }
            if self.policy is not None:
                state["thresholds"] = {
                    "start_temp": self.policy.start_temp,
                    "stop_temp": self.policy.stop_temp,
                    "run_limit_sec": self.policy.run_limit_sec,
                    "max_age_ms": self.policy.max_age_ms,
                }
            return state

    def change_mode(self, mode: str) -> dict:
        if self.policy is None:
            raise ValueError("Chưa bật bộ luật tự động")
        with self.lock:
            self.policy.set_mode(mode, self.send_command, self.audit)
            return self.snapshot()

    def change_thresholds(self, start_temp, stop_temp, run_limit_sec=None) -> dict:
        if self.policy is None:
            raise ValueError("Chưa bật bộ luật tự động")
        if type(start_temp) not in (int, float) or type(stop_temp) not in (int, float):
            raise ValueError("Ngưỡng phải là số thực")
        s_val, p_val = round(float(start_temp), 1), round(float(stop_temp), 1)
        if not (0.0 <= p_val < s_val <= 80.0):
            raise ValueError("Cần thỏa 0 <= stop_temp < start_temp <= 80")
        lim = self._parse_run_limit(run_limit_sec) if run_limit_sec is not None else None
        with self.lock:
            self.policy.start_temp, self.policy.stop_temp = s_val, p_val
            if lim is not None:
                self.run_limit_sec = lim
                self.policy.run_limit_sec = lim
            self.audit("auto_thresholds_changed", start_temp=s_val, stop_temp=p_val,
                       run_limit_sec=self.policy.run_limit_sec)
            return self.snapshot()

    def _tick(self):
        while not self.quit.wait(0.5):
            sample = self.latest_sample() if self.policy is not None else None
            with self.lock:
                now = time.monotonic()
                for cid, r in list(self.commands.items()):
                    self._expire(r, now)
                    if now > r["deadline"] + TRACK_COMMAND_SEC:
                        del self.commands[cid]
                if self.policy is not None:
                    self.policy.tick(sample, self.send_command, self.get_command, self.audit)


def handler_for(service: CommandService, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def respond(self, status: int, body: dict):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path
            if path in DASHBOARD_FILES:
                fname, ctype = DASHBOARD_FILES[path]
                data = (DASHBOARD / fname).read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif path == "/api/telemetry":
                self.respond(HTTPStatus.OK, service.latest_sample(include_mqtt_payload=True))
            elif path == "/api/history":
                mins = parse_qs(url.query).get("minutes", ["30"])[0]
                if mins not in HISTORY_MINUTES:
                    self.respond(HTTPStatus.BAD_REQUEST, {"error": "invalid_history_window"})
                    return
                self.respond(HTTPStatus.OK, read_history(service.db, service.device, int(mins)))
            elif path == "/api/state":
                st = service.snapshot()
                st["topics"] = {
                    "telemetry": f"{service.command_topic.removesuffix('/cmd')}/telemetry",
                    "command": service.command_topic,
                    "ack": service.ack_topic,
                }
                self.respond(HTTPStatus.OK, st)
            elif path == "/api/commands":
                self.respond(HTTPStatus.OK, {"commands": service.list_commands()})
            elif path.startswith("/api/commands/"):
                rec = service.get_command(path.removeprefix("/api/commands/"))
                self.respond(HTTPStatus.OK if rec else HTTPStatus.NOT_FOUND, rec or {"error": "unknown_command"})
            else:
                self.respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in ("/api/commands", "/api/mode", "/api/thresholds"):
                self.respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            auth = self.headers.get("Authorization", "").encode("utf-8")
            if not token or not hmac.compare_digest(auth, f"Bearer {token}".encode("utf-8")):
                service.audit("api_denied", path=path, reason="invalid_token")
                self.respond(HTTPStatus.FORBIDDEN, {"status": "rejected", "reason": "invalid_token"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size)) if 0 < size <= 1024 else {}
                if not isinstance(body, dict):
                    raise ValueError()
                if path == "/api/mode":
                    self.respond(HTTPStatus.OK, service.change_mode(body.get("mode")))
                elif path == "/api/thresholds":
                    self.respond(HTTPStatus.OK, service.change_thresholds(
                        body.get("start_temp"), body.get("stop_temp"), run_limit_sec=body.get("run_limit_sec")
                    ))
                else:
                    cmd = service.send_command(
                        body.get("cmd"),
                        run_limit_sec=body.get("run_limit_sec"),
                        duty_pct=body.get("duty_pct"),
                        rest_sec=body.get("rest_sec"),
                    )
                    self.respond(HTTPStatus.ACCEPTED if cmd["status"] == "pending" else HTTPStatus.CONFLICT, cmd)
            except (ValueError, UnicodeError):
                self.respond(HTTPStatus.BAD_REQUEST, {"error": "invalid_request"})

        do_PUT = do_POST

    return Handler


def main(policy_factory=None, default_log=BASE / "cmd_ack_log.txt"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=8060)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--username", default="sv23110186")
    parser.add_argument("--ca", type=Path)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--device", default="node01")
    parser.add_argument("--topic-prefix", default="sv23110186/node01")
    parser.add_argument("--log", type=Path, default=default_log)
    args = parser.parse_args()

    token = os.environ.get("TH6_API_TOKEN", "")
    if not token:
        parser.error("Cần đặt biến môi trường TH6_API_TOKEN trước khi chạy server")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    service = CommandService(
        host=args.host, port=args.port, username=args.username,
        password=os.environ.get("TH6_MQTT_PASSWORD"), ca=args.ca, db=args.db,
        device=args.device, topic_prefix=args.topic_prefix, log=args.log,
        policy=policy_factory() if policy_factory else None,
    )
    with ThreadingHTTPServer((args.bind, args.http_port), handler_for(service, token)) as srv:
        service.start()
        print(f"Dashboard & API listening on http://{args.bind}:{args.http_port}", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            service.close()


if __name__ == "__main__":
    main()
