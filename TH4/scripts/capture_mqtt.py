"""Thu nhận bản tin MQTT thực tế của TH04 và lưu nguyên dấu thời gian + payload."""

import argparse
from datetime import datetime, timedelta, timezone
import getpass
import json
import os
from pathlib import Path
import threading
import time
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Địa chỉ IP/host của Mosquitto broker")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--username", default="sv23110186")
    parser.add_argument("--topic", default="sv23110186/node01/telemetry")
    parser.add_argument("--seconds", type=float, default=620, help="0 = chạy tới Ctrl+C")
    parser.add_argument("--out", type=Path, default=Path("log_10min.txt"))
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"Tệp đã tồn tại: {args.out}; chọn tên tệp mới để bảo toàn minh chứng.")

    import paho.mqtt.client as mqtt

    password = os.environ.get("TH4_MQTT_PASSWORD") or getpass.getpass("MQTT password (hidden): ")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    zone = timezone(timedelta(hours=7))
    lock = threading.Lock()
    ready, failed = threading.Event(), threading.Event()
    stats = {"received": 0, "retained": 0, "disconnects": 0}
    sub_at = None

    with args.out.open("x", encoding="utf-8") as out:
        def emit(event, **fields):
            line = json.dumps({"received_at": datetime.now(zone).isoformat(timespec="milliseconds"),
                               "event": event, **fields}, ensure_ascii=False)
            with lock:
                out.write(line + "\n")
                out.flush()
            print(line, flush=True)

        def on_connect(cli, userdata, flags, rc, props):
            emit("connect", reason=str(rc))
            if rc.is_failure:
                failed.set()
            else:
                cli.subscribe(args.topic, qos=0)

        def on_subscribe(cli, userdata, mid, rcs, props):
            nonlocal sub_at
            if any(c.is_failure for c in rcs):
                failed.set()
                return
            if sub_at is None:
                sub_at = time.monotonic()
            emit("subscribed", topic=args.topic)
            ready.set()

        def on_disconnect(cli, userdata, flags, rc, props):
            if rc.is_failure:
                stats["disconnects"] += 1
            emit("disconnect", reason=str(rc))

        def on_message(cli, userdata, msg):
            stats["received"] += 1
            if msg.retain:
                stats["retained"] += 1
            emit("message", topic=msg.topic, qos=msg.qos, retained=msg.retain,
                 payload=msg.payload.decode("utf-8", errors="replace"))

        cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                          client_id="th4-sub-" + uuid.uuid4().hex[:8], protocol=mqtt.MQTTv311)
        cli.username_pw_set(args.username, password)
        cli.reconnect_delay_set(min_delay=1, max_delay=5)
        cli.on_connect = on_connect
        cli.on_subscribe = on_subscribe
        cli.on_disconnect = on_disconnect
        cli.on_message = on_message

        emit("session", broker=args.host, port=args.port, topic=args.topic, target_seconds=args.seconds)
        cli.connect_async(args.host, args.port, keepalive=15)
        cli.loop_start()
        try:
            if not ready.wait(30) or failed.is_set():
                emit("error", detail="Không đăng ký được topic sau 30 giây")
                failed.set()
            while ready.is_set() and not failed.is_set():
                if args.seconds and time.monotonic() - sub_at >= args.seconds:
                    break
                time.sleep(0.1)
        except KeyboardInterrupt:
            pass
        finally:
            cli.disconnect()
            cli.loop_stop()
            emit("summary", elapsed_seconds=round(time.monotonic() - sub_at, 3) if sub_at else 0, **stats)

    if failed.is_set() or stats["received"] == 0:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
