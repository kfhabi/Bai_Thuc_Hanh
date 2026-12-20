"""Kiểm chứng phần mềm lập lịch TH10 trên DB tạm, đồng hồ giả lập và MQTT stub."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
from types import SimpleNamespace

from verify_e2e import (
    StubMqttClient, IntegratedHubService, build_audit_logger, make_handler,
    token_digest, http_json, connect_db,
)
from services.irrigation import IrrigationPolicy


class Clock:
    def __init__(self):
        self.wall = datetime.now(timezone(timedelta(hours=7))).replace(second=0, microsecond=0)
        self.elapsed = 100.0

    def advance(self, seconds):
        self.wall += timedelta(seconds=seconds)
        self.elapsed += seconds


class Verification:
    operator = "test-schedule-operator-only-token"
    admin = "test-schedule-admin-only-token"

    def __init__(self, root):
        self.root = root
        self.db = root / "greenhouse.db"
        connect_db(self.db).close()
        self.clock = Clock()
        self.audit = build_audit_logger(root / "access.jsonl")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.audit))
        self.server.tokens = {"operator": token_digest(self.operator), "admin": token_digest(self.admin)}
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.restart()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def restart(self):
        self.policy = IrrigationPolicy(self.db, clock=lambda: self.clock.wall,
                                       monotonic=lambda: self.clock.elapsed)
        self.service = IntegratedHubService(db=self.db, log=self.root / "decisions.jsonl",
                                            backup_dir=self.root / "backups", policy=self.policy)
        self.mqtt = StubMqttClient()
        self.service.client = self.mqtt
        self.service.ready = True
        self.server.service = self.service

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        for handler in list(self.audit.handlers):
            handler.close()
            self.audit.removeHandler(handler)

    def request(self, method, path, token, body=None, expected=200):
        code, result = http_json(self.base, method, path, token, body)
        assert code == expected, (method, path, code, result)
        return result

    def schedules(self):
        return self.request("GET", "/api/schedules", self.operator)

    def mutate(self, action, **fields):
        return self.request("POST", "/api/schedules", self.admin, {"action": action, **fields})

    def add_next(self, duration_sec=10):
        due = self.clock.wall.replace(second=0, microsecond=0) + timedelta(minutes=1)
        clock_text = due.strftime("%H:%M")
        result = self.mutate("add", time=clock_text, duration_sec=duration_sec)
        schedule = next(s for s in result["schedules"] if s["time"] == clock_text)
        self.clock.advance((due - self.clock.wall).total_seconds())
        return schedule["id"]

    def record(self, schedule_id):
        return next(r for r in self.schedules()["history"] if r["schedule_id"] == schedule_id)

    def mode(self, mode):
        result = self.request("PUT", "/api/mode", self.admin, {"mode": mode})
        assert result["mode"] == mode
        return result

    def tick(self, **changes):
        sample = dict(device_id="node01", boot_id="test-boot", seq=1, state="STOPPED",
                      availability="fresh", age_ms=100, temp_valid=True, hum_valid=True,
                      temp=26.0, hum=65.0, rain_valid=True, rain=0,
                      ts=int(self.clock.wall.timestamp() * 1000))
        sample.update(changes)
        self.policy.tick(sample, self.service.send_command, self.service.get_command, self.service.audit)

    def ack(self, state):
        topic, command, qos, retain = self.mqtt.published[-1]
        assert topic == "sv23110186/node01/cmd" and qos == 0 and not retain
        self.service._on_ack(self.mqtt, None, SimpleNamespace(
            topic="sv23110186/node01/ack", retain=False,
            payload=json.dumps({"device_id": "node01", "cmd_id": command["cmd_id"],
                                "result": "executed", "reason": "test_ack", "state": state}).encode(),
        ))
        return command


def run_verification():
    checked = []
    with tempfile.TemporaryDirectory(prefix="th10-schedule-") as tmp:
        v = Verification(Path(tmp))
        try:
            # Quyền đọc/xóa/thêm lịch và kiểm dữ liệu đầu vào qua HTTP thật.
            v.request("GET", "/api/schedules", None, expected=401)
            assert v.schedules()["schedules"] == []
            body = {"action": "add", "time": "08:00", "duration_sec": 15}
            v.request("POST", "/api/schedules", v.operator, body, expected=403)
            v.request("POST", "/api/schedules", v.admin, dict(body, time="25:00"), expected=400)
            v.request("POST", "/api/schedules", v.admin, dict(body, duration_sec=301), expected=400)
            v.request("PUT", "/api/mode", v.operator, {"mode": "schedule"}, expected=403)
            initial = v.mode("schedule")["safety"]
            v.request("POST", "/api/commands", v.operator, {"cmd": "START"}, expected=409)
            v.request("POST", "/api/commands", v.operator,
                      {"cmd": "SET_LIMIT", "run_limit_sec": 300}, expected=409)
            checked.append("rbac_and_input_validation")

            # Một lượt tưới thành công có thời lượng riêng và hai ACK.
            sid = v.add_next(duration_sec=10)
            before = len(v.mqtt.published)
            v.tick()
            assert len(v.mqtt.published) == before + 1
            command = v.mqtt.published[-1][1]
            assert command["cmd"] == "START" and command["run_limit_sec"] == 10
            assert v.request("GET", "/api/state", v.operator)["safety"] == initial
            assert v.service.get_command(command["cmd_id"])["source"] == "schedule"
            assert v.record(sid)["status"] == "pending"
            v.tick()
            assert len(v.mqtt.published) == before + 1
            v.ack("RUNNING")
            v.tick(state="RUNNING")
            assert v.record(sid)["status"] == "running"
            v.clock.advance(9)
            v.tick(state="RUNNING")
            assert len(v.mqtt.published) == before + 1
            v.clock.advance(2)
            v.tick(state="RUNNING")
            assert v.mqtt.published[-1][1]["cmd"] == "STOP"
            assert v.record(sid)["status"] != "completed"
            v.ack("RESTING")
            v.tick(state="RESTING")
            finished = v.record(sid)
            assert finished["status"] == "completed" and finished["cmd_id"] == command["cmd_id"]
            assert finished["started_at"] and finished["finished_at"]
            # Bản sao lưu trực tuyến phải chứa chính các bảng lịch mới.
            backup = v.request("POST", "/api/backup", v.admin, {})
            with closing(sqlite3.connect(v.root / "backups" / backup["file"])) as restored:
                assert restored.execute("SELECT COUNT(*) FROM irrigation_schedules").fetchone()[0] == 1
                assert restored.execute("SELECT status FROM irrigation_runs WHERE schedule_id=?", (sid,)).fetchone() == ("completed",)
            checked.append("schedule_start_duration_stop_ack")
            checked.append("online_backup_contains_schedule_and_history")

            # Mở lại chính DB cũ trong cửa sổ chạy, lượt đã nhận không thể chạy lần hai.
            v.restart()
            assert v.request("GET", "/api/state", v.operator)["mode"] == "schedule"
            assert v.record(sid)["status"] == "completed"
            v.tick()
            assert not v.mqtt.published
            v.mutate("remove", id=sid)
            assert all(s["id"] != sid for s in v.schedules()["schedules"])
            assert v.record(sid)["status"] == "completed"
            checked.append("persistent_mode_history_and_no_duplicate")

            # Lịch chuyển sang bỏ qua khi mưa, dữ liệu không đáng tin hoặc bơm đang bận.
            for changes in ({"rain": 1}, {"rain_valid": False}, {"age_ms": 8000},
                            {"temp_valid": False}, {"state": "FAULT"}, {"state": "RUNNING"}):
                sid = v.add_next()
                v.tick(**changes)
                assert v.record(sid)["status"] == "skipped", (changes, v.record(sid))
                assert v.record(sid)["reason"] and not v.mqtt.published
                v.mutate("remove", id=sid)
            checked.append("rain_invalid_stale_busy_fault_interlocks")

            sid = v.add_next()
            v.mutate("set_enabled", id=sid, enabled=False)
            v.tick()
            assert not v.mqtt.published
            assert not next(s for s in v.schedules()["schedules"] if s["id"] == sid)["enabled"]
            v.mutate("remove", id=sid)
            sid = v.add_next()
            v.clock.advance(20)
            v.restart()
            v.tick()
            assert v.record(sid)["status"] == "skipped"
            assert not v.mqtt.published
            v.mutate("remove", id=sid)
            checked.append("disabled_and_missed_schedule")

            # Không có ACK của START: không được xác nhận lượt tưới thành công.
            sid = v.add_next()
            v.tick()
            cid = v.mqtt.published[-1][1]["cmd_id"]
            v.service.commands[cid]["deadline"] = time.monotonic() - 1
            v.tick()
            assert v.mqtt.published[-1][1]["cmd"] == "STOP"
            assert v.record(sid)["status"] != "completed"
            v.ack("STOPPED")
            v.tick()
            assert v.record(sid)["status"] in {"failed", "interrupted"}
            assert v.record(sid)["reason"]
            v.mutate("remove", id=sid)
            checked.append("start_ack_timeout")

            # Mưa giữa lượt tưới phải yêu cầu dừng, mất ACK của STOP phải ghi gián đoạn.
            sid = v.add_next()
            v.tick()
            v.ack("RUNNING")
            v.tick(state="RUNNING")
            v.tick(state="RUNNING", rain=1)
            stop = v.mqtt.published[-1][1]
            assert stop["cmd"] == "STOP"
            v.service.commands[stop["cmd_id"]]["deadline"] = time.monotonic() - 1
            v.tick()
            assert v.record(sid)["status"] == "interrupted"
            assert "stop_unconfirmed" in v.record(sid)["reason"]
            v.mutate("remove", id=sid)
            checked.append("active_rain_and_stop_ack_timeout")

            # Phục hồi khi tiến trình chết trong lúc lệnh START chưa được ACK.
            sid = v.add_next()
            v.tick()
            assert v.record(sid)["status"] == "pending"
            v.restart()
            assert v.record(sid)["status"] == "interrupted"
            v.tick()
            assert not v.mqtt.published
            v.mutate("remove", id=sid)
            checked.append("inflight_restart_not_replayed")

            # Firmware có thể đã tự dừng, lịch lặp lại ngày sau vẫn phải chạy đúng một lần.
            sid = v.add_next(duration_sec=3)
            due = v.clock.wall
            for day in range(2):
                before = len(v.mqtt.published)
                v.tick()
                v.ack("RUNNING")
                v.tick(state="RUNNING")
                v.clock.advance(3)
                v.tick(state="RESTING", seq=2)
                assert v.record(sid)["status"] == "completed"
                assert len(v.mqtt.published) == before + 1
                if day == 0:
                    v.clock.advance((due + timedelta(days=1) - v.clock.wall).total_seconds())
            dates = [r["scheduled_at"] for r in v.schedules()["history"] if r["schedule_id"] == sid]
            assert len(dates) == len(set(dates)) == 2
            v.mutate("remove", id=sid)
            checked.append("firmware_timer_telemetry_and_daily_recurrence")

            # STOP thủ công vẫn có ưu tiên trong chế độ lịch.
            sid = v.add_next()
            v.tick()
            v.ack("RUNNING")
            v.tick(state="RUNNING")
            v.request("POST", "/api/commands", v.operator, {"cmd": "STOP"}, expected=202)
            assert v.mqtt.published[-1][1]["cmd"] == "STOP"
            assert v.record(sid)["status"] in {"interrupted", "stopped"}
            v.mutate("remove", id=sid)
            v.mode("manual")
            v.restart()
            assert v.request("GET", "/api/state", v.operator)["mode"] == "manual"
            checked.append("operator_stop_and_manual_mode_restart")
        finally:
            v.close()
    print(json.dumps({"mode": "software_simulation", "passed": True, "checked": checked},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_verification()
