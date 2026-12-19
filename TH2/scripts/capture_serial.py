"""Thu log Serial TH02 và tách thành CSV mẫu, sự kiện và độ trễ phản hồi ('?' -> #PONG).

Ví dụ:
    python scripts/capture_serial.py --port COM3 --out-dir data --samples 40 --probe-count 10
"""
from __future__ import annotations
import argparse
import csv
from datetime import datetime
from pathlib import Path
import re
import time

SAMPLE_FIELDS = "boot_id session_id mode seq t_ms dt_ms temp_c rh_pct valid error adc_raw adc_percent adc_mv temp_ma5 rh_ma5 read_ms".split()
EVENT_FIELDS = "boot_id session_id mode id t_ms type detail".split()
PROBE_FIELDS = "boot_id session_id mode probe_id sample_seq sample_t_ms host_send_ms host_receive_ms host_rtt_ms device_pong_t_ms status".split()
FILE_FIELDS = {"sample": ("samples", SAMPLE_FIELDS), "event": ("events", EVENT_FIELDS), "probe": ("probes", PROBE_FIELDS)}


def parse_line(line: str):
    if line.startswith("#EVENT,"):
        row = next(csv.reader([line[len("#EVENT,"):]]))
        return ("event", row) if len(row) == len(EVENT_FIELDS) else None
    if not line or line.startswith("#") or line.startswith("boot_id,"):
        return None
    row = next(csv.reader([line]))
    if len(row) == len(SAMPLE_FIELDS) and row[2] in ("millis", "delay") and row[3].isdigit() and row[8] in ("0", "1"):
        return ("sample", row)
    return None


class CaptureFiles:
    def __init__(self, directory: Path, stamp: str):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.stamp = stamp
        self.streams = {}
        self.writers = {}
        self.counts = {}

    def write(self, kind: str, row: list) -> int:
        identity = tuple(row[:3])
        key = identity + (kind,)
        if key not in self.writers:
            safe = lambda s: re.sub(r"[^A-Za-z0-9_.-]", "_", str(s))
            suffix, fields = FILE_FIELDS[kind]
            path = self.directory / f"TH02-{safe(row[2])}-{safe(row[1])}-{self.stamp}-{suffix}.csv"
            stream = path.open("x", encoding="utf-8", newline="")
            writer = csv.writer(stream)
            writer.writerow(fields)
            self.streams[key], self.writers[key] = stream, writer
            print(f"Saving: {path}", flush=True)
        self.writers[key].writerow(row)
        self.streams[key].flush()
        if kind == "sample":
            self.counts[identity] = self.counts.get(identity, 0) + 1
        return self.counts.get(identity, 0)

    def close(self):
        for stream in self.streams.values():
            stream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Cổng USB Serial của ESP32 (vd: COM3)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--out-dir", type=Path, default=Path("data"))
    parser.add_argument("--samples", type=int, default=40, help="Số mẫu cần thu (0 = cho tới Ctrl+C)")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--probe-count", type=int, default=0, help="Số lần gửi '?' đo thời gian phản hồi")
    parser.add_argument("--reset", action="store_true", help="Khởi động lại ESP32 qua chân RTS để thu từ seq=1")
    args = parser.parse_args()

    import serial

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    files = CaptureFiles(args.out_dir, stamp)
    raw_path = args.out_dir / f"TH02-{stamp}-serial.log"
    started = time.monotonic()
    completed = False
    probes_sent = 0
    scheduled_probe = None  # (identity, seq, sample_t_ms, send_at)
    inflight_probe = None   # (identity, seq, sample_t_ms, sent_at)

    try:
        with serial.Serial(args.port, args.baud, timeout=0.025 if args.probe_count else 0.5, write_timeout=1) as dev, \
                raw_path.open("x", encoding="utf-8") as raw:
            if args.reset:
                dev.dtr = False; dev.rts = True; time.sleep(0.12); dev.rts = False
                dev.reset_input_buffer()
            print(f"Connected {args.port}. Raw log: {raw_path}. Nhấn EN/RESET nếu cần thu từ đầu khởi động.", flush=True)
            partial = b""
            while not args.timeout or time.monotonic() - started < args.timeout:
                now = time.monotonic()
                if inflight_probe and now - inflight_probe[3] >= 4.0:
                    ident, seq, st_ms, sent = inflight_probe
                    inflight_probe = None
                    files.write("probe", [*ident, probes_sent, seq, st_ms, f"{(sent - started)*1000:.3f}", "", "", "", "timeout"])
                if scheduled_probe and not inflight_probe and now >= scheduled_probe[3]:
                    ident, seq, st_ms, _ = scheduled_probe
                    scheduled_probe = None
                    dev.write(b"?")
                    probes_sent += 1
                    inflight_probe = (ident, seq, st_ms, time.monotonic())
                if completed and not inflight_probe:
                    break

                chunk = dev.readline()
                if not chunk:
                    continue
                rx_at = time.monotonic()
                partial += chunk
                if not chunk.endswith(b"\n"):
                    continue
                line = partial.decode("utf-8", errors="replace").rstrip("\r\n")
                partial = b""
                raw.write(line + "\n")
                raw.flush()
                print(line, flush=True)

                m = re.fullmatch(r"#PONG,(\d+)", line)
                if inflight_probe and m:
                    ident, seq, st_ms, sent = inflight_probe
                    inflight_probe = None
                    files.write("probe", [*ident, probes_sent, seq, st_ms,
                                          f"{(sent - started)*1000:.3f}", f"{(rx_at - started)*1000:.3f}",
                                          f"{(rx_at - sent)*1000:.3f}", m.group(1), "ok"])
                    continue

                try:
                    rec = parse_line(line)
                except csv.Error:
                    rec = None
                if rec:
                    if completed and rec[0] == "sample":
                        continue
                    count = files.write(*rec)
                    if rec[0] == "sample":
                        completed = bool(args.samples and count >= args.samples)
                        if args.probe_count and probes_sent < args.probe_count and not completed and not inflight_probe and not scheduled_probe:
                            scheduled_probe = (tuple(rec[1][:3]), rec[1][3], rec[1][4], rx_at + 0.25)
    except KeyboardInterrupt:
        print("Capture stopped; received data kept.")
    finally:
        files.close()
    if args.samples and not completed:
        raise SystemExit("Chưa đủ số mẫu yêu cầu; kiểm tra file log thô.")


if __name__ == "__main__":
    main()
