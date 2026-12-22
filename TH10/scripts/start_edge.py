"""Khởi chạy TH10 tại biên trên Linux/Raspberry Pi (cũng dùng được trên Windows)."""

import argparse
from datetime import datetime, timedelta, timezone
from getpass import getpass
import os
from pathlib import Path
import signal
import site
import socket
import ssl
import subprocess
import sys
import time


TH10 = Path(__file__).resolve().parents[1]
VN_TZ = timezone(timedelta(hours=7))
sys.path.insert(0, str(TH10))

from services.web_accounts import accounts_initialized  # noqa: E402


def read_secret(name, min_length=1):
    value = os.environ.get(name, "")
    if len(value) < min_length or not value.strip():
        if not sys.stdin.isatty():
            raise ValueError(f"Thiếu {name} trong môi trường chạy không tương tác")
        value = getpass(f"{name}: ")
    if len(value) < min_length or not value.strip():
        raise ValueError(f"{name} phải có ít nhất {min_length} ký tự")
    return value


def wait_broker(host, port, ca):
    context = ssl.create_default_context(cafile=str(ca))
    deadline = time.monotonic() + 30
    while True:
        try:
            with socket.create_connection((host, port), timeout=2) as tcp:
                with context.wrap_socket(tcp, server_hostname=host):
                    return
        except ssl.SSLCertVerificationError:
            raise
        except OSError:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Broker chưa sẵn sàng tại {host}:{port}")
            time.sleep(1)


def stop_requested(_signal, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--broker-host", required=True, help="IP/DNS đang được ESP32 sử dụng")
    parser.add_argument("--bind", default="127.0.0.1", help="Địa chỉ lắng nghe HTTPS của Hub")
    parser.add_argument("--hub-port", type=int, default=8443)
    parser.add_argument("--skip-broker", action="store_true", help="Dùng Broker đã chạy")
    parser.add_argument("--insecure-http", action="store_true", help="Chỉ dùng để thử trên loopback")
    args = parser.parse_args()
    if args.insecure_http and args.bind not in {"127.0.0.1", "localhost"}:
        parser.error("HTTP thử nghiệm chỉ được bind vào loopback")

    private = TH10 / "broker" / "private"
    ca, cert, key = (private / name for name in ("ca.crt", "server.crt", "server.key"))
    required = [ca]
    if not args.skip_broker:
        required.extend([cert, key, private / "passwords"])
    if not args.insecure_http:
        required.extend([cert, key])
    for path in required:
        if not path.is_file():
            parser.error(f"Thiếu {path}; xem SETUP_PI.md để chuyển cấu hình TLS của firmware đang dùng")

    processes = []
    try:
        credentials = {name: read_secret(name, length) for name, length in (
            ("TH10_INGEST_PASSWORD", 1), ("TH10_CONTROL_PASSWORD", 1),
            ("TH10_OPERATOR_TOKEN", 24), ("TH10_ADMIN_TOKEN", 24),
        )}
        if credentials["TH10_OPERATOR_TOKEN"] == credentials["TH10_ADMIN_TOKEN"]:
            raise ValueError("Token Operator và Admin phải khác nhau")
        if not accounts_initialized(TH10 / "data" / "accounts.db"):
            credentials["TH10_ADMIN_PASSWORD"] = read_secret("TH10_ADMIN_PASSWORD", 10)
            credentials["TH10_OPERATOR_PASSWORD"] = read_secret("TH10_OPERATOR_PASSWORD", 10)
        env = {**os.environ, **credentials, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
        env["TH5_MQTT_PASSWORD"] = credentials["TH10_INGEST_PASSWORD"]
        python = sys.executable
        if os.name == "nt" and sys.prefix != sys.base_prefix:
            # Use CPython directly so stopping the Windows venv launcher leaves no child server.
            python = sys._base_executable
            env["PYTHONPATH"] = os.pathsep.join(site.getsitepackages() + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))

        if not args.skip_broker:
            subprocess.run(["docker", "compose", "-f", str(TH10 / "docker-compose.yml"), "up", "-d"],
                           check=True)
        wait_broker(args.broker_host, 8883, ca)
        stamp = datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S_%f")
        db = TH10 / "data" / "greenhouse.db"
        logs = TH10 / "logs"

        ingest = [python, str(TH10.parent / "TH5" / "ingest_service.py"),
                  "--host", args.broker_host, "--port", "8883", "--mqtt-ca", str(ca),
                  "--username", "ingest-service", "--topic", "sv23110186/+/telemetry",
                  "--device", "any", "--db", str(db), "--log", str(logs / f"ingest_{stamp}.jsonl")]
        hub = [python, str(TH10 / "services" / "hub_server.py"),
               "--bind", args.bind, "--port", str(args.hub_port),
               "--mqtt-host", args.broker_host, "--mqtt-port", "8883", "--mqtt-ca", str(ca),
               "--db", str(db), "--audit", str(logs / f"access_{stamp}.jsonl"),
               "--decision-log", str(logs / f"decisions_{stamp}.jsonl")]
        hub += ["--insecure-http"] if args.insecure_http else ["--cert", str(cert), "--key", str(key)]

        signal.signal(signal.SIGTERM, stop_requested)
        for name, command in (("Ingest", ingest), ("Hub TH10", hub)):
            print(f"Khởi động {name}...", flush=True)
            processes.append(subprocess.Popen(command, env=env, cwd=TH10.parent))
        dashboard_host = args.broker_host if args.bind == "0.0.0.0" else args.bind
        print(f"Dashboard: {'http' if args.insecure_http else 'https'}://{dashboard_host}:{args.hub_port}/", flush=True)
        while all(proc.poll() is None for proc in processes):
            time.sleep(0.5)
        raise RuntimeError("Một dịch vụ TH10 đã dừng; đang đóng phiên")
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Không thể chạy TH10: {exc}", file=sys.stderr)
        return 1
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in processes:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
