"""Kiểm thử TH10 bằng MQTT thật, tiến trình thật và node giả lập trên loopback.

MQTT/HTTP không mã hóa chỉ dùng trong thử nghiệm cô lập này; không nối nhà kính.
"""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import site
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import URLError

import paho.mqtt.client as mqtt

from verify_e2e import http_json


REPO = Path(__file__).resolve().parents[2]
VN_TZ = timezone(timedelta(hours=7))
TOPIC = "edge-test/node01"
BROKER_EXE = Path(os.environ.get("MOSQUITTO_EXE", r"C:\Program Files\mosquitto\mosquitto.exe"))


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class SimulatedNode:
    def __init__(self, port):
        self.lock = threading.Lock()
        self.commands, self.seq = [], 0
        self.state, self.timer, self.last_sample = "STOPPED", 0, 0
        self.ready = threading.Event()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        self.client.on_connect = lambda client, *args: client.subscribe(TOPIC + "/cmd", qos=0)
        self.client.on_subscribe = lambda *args: self.ready.set()
        self.client.on_message = self.on_command
        self.client.connect("127.0.0.1", port)
        self.client.loop_start()

    def on_command(self, client, userdata, message):
        command = json.loads(message.payload)
        action = command["cmd"]
        with self.lock:
            self.commands.append((datetime.now(VN_TZ), command))
            if action == "START" and self.state == "STOPPED":
                self.state, self.timer = "RUNNING", time.monotonic() + command["run_limit_sec"]
                accepted = True
            elif action == "STOP":
                self.state, self.timer = "RESTING", time.monotonic() + 6
                accepted = True
            else:
                accepted = False
            ack = {"device_id": "node01", "cmd_id": command["cmd_id"], "state": self.state,
                   "result": "executed" if accepted else "rejected", "reason": "node_simulation"}
        client.publish(TOPIC + "/ack", json.dumps(ack), qos=0, retain=False)

    def pulse(self):
        now = time.monotonic()
        with self.lock:
            if self.state == "RUNNING" and now >= self.timer:
                self.state, self.timer = "RESTING", now + 6
            elif self.state == "RESTING" and now >= self.timer:
                self.state = "STOPPED"
            if now - self.last_sample < 3:
                return
            self.last_sample = now
            self.seq += 1
            sample = self.seq, self.state
        seq, state = sample
        payload = {"device_id": "node01", "boot_id": "edge-test-boot", "seq": seq,
                   "uptime": seq * 3, "temp": 27.0, "hum": 63.0, "temp_unit": "C",
                   "hum_unit": "%", "temp_valid": True, "hum_valid": True,
                   "state": state, "rain": 0, "rain_unit": "binary", "rain_valid": True,
                   "sample_age_ms": 0}
        self.client.publish(TOPIC + "/telemetry", json.dumps(payload), qos=0, retain=False)

    def close(self):
        self.client.disconnect()
        self.client.loop_stop()


def run_verification():
    started = time.monotonic()
    assert BROKER_EXE.is_file(), "Không tìm thấy mosquitto.exe; có thể đặt MOSQUITTO_EXE."
    with tempfile.TemporaryDirectory(prefix="th10-edge-mqtt-") as folder:
        root = Path(folder)
        db = root / "greenhouse.db"
        mqtt_port, http_port = free_port(), free_port()
        while mqtt_port == http_port:
            http_port = free_port()
        base = f"http://127.0.0.1:{http_port}"
        operator, admin = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        env = {**os.environ, "TH10_OPERATOR_TOKEN": operator, "TH10_ADMIN_TOKEN": admin,
               "TH5_MQTT_PASSWORD": "loopback-test", "TH10_INGEST_PASSWORD": "loopback-test",
               "TH10_CONTROL_PASSWORD": "loopback-test"}
        python_exe = sys.executable
        if os.name == "nt" and sys.prefix != sys.base_prefix:
            # Venv redirector on Windows can leave its child running upon terminate().
            # Start CPython directly, retaining dependencies from the selected venv.
            python_exe = sys._base_executable
            env["PYTHONPATH"] = os.pathsep.join(site.getsitepackages())
        processes, node = {}, None

        def launch(name, args, log_name):
            with (root / log_name).open("ab") as log:
                processes[name] = subprocess.Popen(
                    args, stdout=log, stderr=subprocess.STDOUT, cwd=REPO, env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def stop(name):
            proc = processes.pop(name, None)
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)

        def wait_for(check, description, timeout=10):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                for name, proc in processes.items():
                    assert proc.poll() is None, f"{name} dừng sớm: {proc.returncode}"
                if node is not None:
                    node.pulse()
                try:
                    result = check()
                except (URLError, OSError):
                    result = None
                if result:
                    return result
                time.sleep(0.1)
            raise TimeoutError(description)

        def request(method, path, token=operator, body=None):
            code, result = http_json(base, method, path, token, body)
            assert code == 200, (method, path, code, result)
            return result

        def hub():
            launch("hub", [python_exe, "-B", "-u", str(REPO / "TH10/services/hub_server.py"),
                          "--bind", "127.0.0.1", "--port", str(http_port), "--insecure-http",
                          "--mqtt-port", str(mqtt_port), "--topic-root", "edge-test", "--db", str(db),
                          "--backup-dir", str(root / "backups"), "--audit", str(root / "access.jsonl"),
                          "--decision-log", str(root / "decisions.jsonl")], "hub.log")
            return wait_for(lambda: request("GET", "/api/state").get("broker_ready"), "Hub chưa kết nối broker")

        def history_row(sid):
            history = request("GET", "/api/schedules")["history"]
            return next((r for r in history if r["schedule_id"] == sid), None)

        def broker_ready():
            with socket.create_connection(("127.0.0.1", mqtt_port), timeout=0.2):
                return True

        def hub_port_closed():
            try:
                with socket.create_connection(("127.0.0.1", http_port), timeout=0.2):
                    return False
            except OSError:
                return True

        try:
            config = root / "mosquitto.conf"
            config.write_text(f"listener {mqtt_port} 127.0.0.1\nallow_anonymous true\npersistence false\n",
                              encoding="ascii")
            launch("broker", [str(BROKER_EXE), "-c", str(config)], "broker.log")
            wait_for(broker_ready, "Broker chưa mở cổng")
            launch("ingest", [python_exe, "-B", "-u", str(REPO / "TH5/ingest_service.py"),
                             "--host", "127.0.0.1", "--port", str(mqtt_port), "--topic", TOPIC + "/telemetry",
                             "--db", str(db), "--log", str(root / "telemetry.jsonl")], "ingest.log")
            hub()
            node = SimulatedNode(mqtt_port)
            assert node.ready.wait(5), "Node mô phỏng chưa đăng ký topic lệnh"
            wait_for(lambda: request("GET", "/api/telemetry?device=node01").get("availability") == "fresh",
                     "Chưa thu được telemetry thật qua MQTT")
            request("PUT", "/api/mode", admin, {"mode": "schedule"})
            now = datetime.now(VN_TZ)
            if now.second >= 58:
                wait_for(lambda: datetime.now(VN_TZ).minute != now.minute, "Chưa tới phút mới")
            due = datetime.now(VN_TZ).replace(second=0, microsecond=0) + timedelta(minutes=1)
            schedules = request("POST", "/api/schedules", admin,
                                {"action": "add", "time": due.strftime("%H:%M"), "duration_sec": 3})["schedules"]
            sid = schedules[0]["id"]

            # Luồng điều khiển chạy ở worker của Hub, không gọi policy.tick từ bài kiểm thử.
            wait_for(lambda: node.commands, "Đến giờ nhưng node chưa nhận START", timeout=70)
            begin, command = node.commands[0]
            assert command["cmd"] == "START" and command["run_limit_sec"] == 3
            def completed():
                row = history_row(sid)
                return row if row and row["status"] == "completed" else None

            finished = wait_for(completed, "Lượt tưới chưa được xác nhận kết thúc", timeout=12)
            assert finished["cmd_id"] == command["cmd_id"]
            stop("hub")
            wait_for(hub_port_closed, "Hub cũ chưa đóng cổng HTTP")
            hub()
            assert request("GET", "/api/state")["mode"] == "schedule"
            assert history_row(sid) == finished
            restart_seconds = (datetime.now(VN_TZ) - due).total_seconds()
            until = time.monotonic() + 2
            wait_for(lambda: time.monotonic() >= until, "Đợi kiểm tra không lặp lại lệnh")
            assert sum(cmd["cmd"] == "START" for _, cmd in node.commands) == 1
            with closing(sqlite3.connect(db)) as conn:
                received = conn.execute("SELECT COUNT(*) FROM telemetry WHERE device_id='node01'").fetchone()[0]
            assert received > 0
            delay_ms = round((begin - due).total_seconds() * 1000)
            assert 0 <= delay_ms <= 15000, delay_ms
            result = {"mode": "loopback_software_simulation_real_mqtt_http_no_tls", "passed": True,
                      "scheduled_at": due.isoformat(), "dispatch_delay_ms": delay_ms,
                      "commands": [cmd["cmd"] for _, cmd in node.commands], "samples_received": received,
                      "history_status": finished["status"], "hub_restart_after_due_sec": round(restart_seconds, 2),
                      "mode_restored": True, "duplicate_start": 0}
        except Exception:
            for file in root.glob("*.log"):
                print(f"{file.name}\n{file.read_text(encoding='utf-8', errors='replace')[-2000:]}", file=sys.stderr)
            raise
        finally:
            if node is not None:
                node.close()
            for name in list(reversed(processes)):
                stop(name)
    result["elapsed_seconds"] = round(time.monotonic() - started, 2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_verification()
