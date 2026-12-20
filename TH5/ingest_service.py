"""Bộ thu nhận MQTT -> SQLite WAL (TH05, hỗ trợ cả đơn node và đa node/TLS cho TH08-TH10).

Ví dụ:
    python ingest_service.py --host 127.0.0.1 --log logs/live.jsonl
    python ingest_service.py --host $broker --port 8883 --mqtt-ca ../TH8/broker/private/ca.crt --topic "sv23110186/+/telemetry" --device ""
"""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import getpass
import json
import os
from pathlib import Path
import queue
import sqlite3
import sys
import threading
import time
import uuid

from th5_common import BASE_DIR, DEFAULT_DB, ValidationError, connect_db, insert_record, validate_payload

VN_TZ = timezone(timedelta(hours=7))


class JsonLog:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = path.open("x", encoding="utf-8")
        self.counts = Counter()

    def emit(self, event: str, **fields):
        if event == "record":
            self.counts[fields["status"]] += 1
        line = json.dumps({"time": datetime.now(VN_TZ).isoformat(timespec="milliseconds"),
                           "event": event, **fields}, ensure_ascii=True, allow_nan=False)
        self.stream.write(line + "\n")
        self.stream.flush()
        print(line, flush=True)

    def close(self):
        self.stream.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--mqtt-ca", type=Path, help="Chứng chỉ CA khi kết nối MQTT qua TLS (cổng 8883)")
    parser.add_argument("--username", default="sv23110186")
    parser.add_argument("--topic", default="sv23110186/node01/telemetry", help="Hỗ trợ cả wildcard sv23110186/+/telemetry")
    parser.add_argument("--device", default="node01", help="Ràng buộc device_id (đặt rỗng '' khi thu đa node)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--seconds", type=float, default=0, help="0 = chạy tới Ctrl+C")
    parser.add_argument("--dedup-window-seconds", type=float, default=30)
    args = parser.parse_args(argv)

    if args.log is None:
        args.log = BASE_DIR / "logs" / f"ingest_{datetime.now(VN_TZ).strftime('%Y%m%dT%H%M%S_%f+0700')}.jsonl"
    if args.log.exists():
        parser.error(f"File log đã tồn tại: {args.log}; chọn tên mới để bảo toàn minh chứng.")

    import paho.mqtt.client as mqtt

    password = os.environ.get("TH5_MQTT_PASSWORD") or os.environ.get("TH10_INGEST_PASSWORD")
    if password is None:
        password = getpass.getpass(f"MQTT password ({args.username}): ")

    conn = connect_db(args.db)
    log = JsonLog(args.log)
    inbox: queue.Queue = queue.Queue(maxsize=2000)
    failed = threading.Event()
    sub_at = None
    dedup_ms = round(args.dedup_window_seconds * 1000)

    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="th5-ingest-" + uuid.uuid4().hex[:10], protocol=mqtt.MQTTv311)
    if args.mqtt_ca is not None:
        cli.tls_set(ca_certs=str(args.mqtt_ca.expanduser()))
    cli.username_pw_set(args.username, password)
    cli.reconnect_delay_set(min_delay=1, max_delay=5)

    def on_connect(c, userdata, flags, rc, props):
        if rc.is_failure:
            log.emit("connect_failed", reason=str(rc))
            failed.set()
        else:
            c.subscribe(args.topic, qos=1)

    def on_subscribe(c, userdata, mid, rcs, props):
        nonlocal sub_at
        if any(code.is_failure for code in rcs):
            failed.set()
            return
        if sub_at is None:
            sub_at = time.monotonic()
        log.emit("subscribed", topic=args.topic)

    def on_message(c, userdata, msg):
        try:
            inbox.put_nowait((bytes(msg.payload), time.time_ns() // 1_000_000, time.perf_counter(), msg.topic, bool(msg.retain)))
        except queue.Full:
            log.emit("record", status="dropped", reason="ingest_queue_full", topic=msg.topic)

    cli.on_connect = on_connect
    cli.on_subscribe = on_subscribe
    cli.on_message = on_message

    def consume(item):
        payload, rx_ms, t0, topic, retained = item
        try:
            rec = validate_payload(payload)
            dev_filter = "" if args.device in ("", "*", "any") else args.device
            expected = dev_filter or (topic.split("/")[1] if "+" in args.topic and len(topic.split("/")) >= 3 else "")
            if expected and rec["device_id"] != expected:
                raise ValidationError(f"device_id '{rec['device_id']}' != '{expected}'")
            st = insert_record(conn, rec, received_at_ms=rx_ms, dedup_window_ms=dedup_ms)
            log.emit("record", received_at_ms=rx_ms, topic=topic, retained=retained, status=st,
                     device_id=rec["device_id"], boot_id=rec["boot_id"], seq=rec["seq"],
                     quality_reason=rec["quality_reason"], latency_ms=round((time.perf_counter() - t0) * 1000, 3))
        except ValidationError as exc:
            log.emit("record", received_at_ms=rx_ms, topic=topic, retained=retained, status="rejected", reason=str(exc))
        except sqlite3.Error as exc:
            log.emit("record", received_at_ms=rx_ms, topic=topic, retained=retained, status="db_error", reason=str(exc))

    started = time.monotonic()
    try:
        log.emit("session", broker=args.host, port=args.port, topic=args.topic, db=str(args.db.resolve()))
        cli.connect_async(args.host, args.port, keepalive=30)
        cli.loop_start()
        while not failed.is_set():
            now = time.monotonic()
            if sub_at is None and now - started >= 30:
                log.emit("error", reason="subscription_timeout")
                failed.set()
                break
            if sub_at is not None and args.seconds and now - sub_at >= args.seconds:
                break
            try:
                consume(inbox.get(timeout=0.1))
            except queue.Empty:
                pass
    except KeyboardInterrupt:
        pass
    finally:
        cli.disconnect()
        cli.loop_stop()
        while not inbox.empty():
            consume(inbox.get_nowait())
        log.emit("summary", elapsed_seconds=round(time.monotonic() - started, 3), counts=dict(log.counts))
        conn.close()
        log.close()
    return 1 if (failed.is_set() or log.counts["db_error"] or log.counts["dropped"]) else 0


if __name__ == "__main__":
    sys.exit(main())
