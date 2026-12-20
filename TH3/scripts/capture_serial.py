"""Thu log Serial TH03 và lưu thành file .log, -events.csv và -timer.csv.

Ví dụ:
    python scripts/capture_serial.py --port COM3 --interactive --quiet-timing --seconds 0
"""
import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import threading
import time

try:
    import serial
except ImportError:
    raise SystemExit("Thiếu pyserial. Cài bằng: python -m pip install -r scripts/requirements.txt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Cổng USB Serial của ESP32 (vd: COM3)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--seconds", type=float, default=180, help="0 = thu tới khi bấm Ctrl+C")
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--interactive", action="store_true", help="Gõ lệnh gửi xuống ESP32 ngay khi đang thu")
    parser.add_argument("--quiet-timing", action="store_true", help="Ẩn dòng timer/millis trên màn hình (vẫn lưu đủ vào file)")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone(timedelta(hours=7))).strftime("%Y%m%d-%H%M%S-%f")
    stem = args.out / f"TH03-{stamp}"
    stop = threading.Event()

    def send_loop(dev):
        while not stop.is_set():
            try:
                cmd = input().strip()
            except (EOFError, KeyboardInterrupt):
                return
            if stop.is_set() or not cmd:
                continue
            try:
                dev.write((cmd + "\n").encode("ascii", errors="ignore"))
            except (serial.SerialException, OSError):
                return

    with serial.Serial(args.port, args.baud, timeout=0.1, write_timeout=1) as dev, \
            open(f"{stem}-serial.log", "w", encoding="utf-8", newline="") as raw, \
            open(f"{stem}-events.csv", "w", encoding="utf-8", newline="") as ev_f, \
            open(f"{stem}-timer.csv", "w", encoding="utf-8", newline="") as tm_f:
        events, timer = csv.writer(ev_f), csv.writer(tm_f)
        events.writerow(["t_ms", "type", "detail"])
        timer.writerow(["t_ms", "type", "detail"])
        print(f"Connected {args.port}. Files: {stem}-serial.log / -events.csv / -timer.csv", flush=True)
        if args.interactive:
            print("Nhập lệnh (HELP, STATUS, PWM 50, START, STOP, FAULT ON, RESET, LOAD OFF, LOAD ON, TIMER OFF, BUSY):", flush=True)
            threading.Thread(target=send_loop, args=(dev,), daemon=True).start()

        pending = b""
        started = time.monotonic()
        try:
            while not args.seconds or time.monotonic() - started < args.seconds:
                chunk = dev.read(max(1, min(dev.in_waiting, 4096)))
                if not chunk:
                    continue
                pending += chunk
                while b"\n" in pending:
                    raw_line, pending = pending.split(b"\n", 1)
                    line = raw_line.decode("utf-8", errors="replace").rstrip("\r")
                    raw.write(line + "\n")
                    try:
                        row = next(csv.reader([line]))
                    except csv.Error:
                        row = []
                    is_timing = len(row) == 3 and row[0].isdigit() and row[1] in {"timer", "millis"}
                    if not (args.quiet_timing and is_timing):
                        print(line, flush=True)
                    if len(row) == 3 and row[0].isdigit():
                        events.writerow(row)
                        if row[1] in {"timer", "millis", "timer_config"}:
                            timer.writerow(row)
                raw.flush(); ev_f.flush(); tm_f.flush()
        except KeyboardInterrupt:
            print("\nCapture stopped.", flush=True)
        except (serial.SerialException, OSError) as exc:
            print(f"\nDisconnected: {exc}", file=sys.stderr)
        finally:
            stop.set()


if __name__ == "__main__":
    main()
