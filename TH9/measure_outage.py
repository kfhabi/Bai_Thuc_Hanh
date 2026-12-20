"""Đối chiếu log Serial TH9 với JSONL của TH5 theo device_id, boot_id và seq."""

import argparse
from collections import Counter
import json
from pathlib import Path


def read_events(path, prefix=""):
    with path.open(encoding="utf-8-sig") as stream:
        for number, raw in enumerate(stream, 1):
            line = raw.strip()
            if prefix:
                position = line.find(prefix)
                if position < 0 or not line[position + len(prefix):].startswith("{"):
                    continue
                line = line[position + len(prefix):]
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{path.name}:{number}: JSON không hợp lệ") from exc
            if not isinstance(row, dict):
                raise ValueError(f"{path.name}:{number}: cần một đối tượng JSON")
            yield row


def get_window(serial_events, window):
    intervals = []
    start = None
    for row in serial_events:
        if row.get("event") == "outage_start":
            if start is not None:
                raise ValueError("Thiếu mốc outage_end của lần ngắt trước")
            start = row
        elif row.get("event") == "outage_end":
            if start is None or any(
                start.get(key) != row.get(key) for key in ("device_id", "boot_id")
            ):
                raise ValueError("Mốc outage_end thiếu hoặc không khớp outage_start")
            intervals.append((start, row))
            start = None
    if not 1 <= window <= len(intervals):
        raise ValueError(f"Chỉ tìm thấy {len(intervals)} khoảng ngắt có đủ hai mốc")
    return intervals[window - 1]


def analyze(serial_events, ingest_events, window):
    start, end = get_window(serial_events, window)
    device, boot = start.get("device_id"), start.get("boot_id")
    first, last = start.get("first_seq"), end.get("last_seq")
    start_ms, end_ms = start.get("uptime_ms"), end.get("uptime_ms")
    if not device or not boot or any(type(n) is not int for n in (first, last, start_ms, end_ms)):
        raise ValueError("Mốc ngắt thiếu định danh, số thứ tự hoặc uptime")
    if not 1 <= first <= last or (end_ms - start_ms) % (2**32) < 120_000:
        raise ValueError("Khoảng ngắt phải dài ít nhất 120 giây và có mẫu phát sinh")

    def in_window(row):
        return (
            row.get("device_id") == device and row.get("boot_id") == boot
            and type(row.get("seq")) is int and first <= row["seq"] <= last
        )

    generated = {
        row["seq"]: row for row in serial_events
        if row.get("event") == "sample" and in_window(row)
    }
    if len(generated) != last - first + 1:
        raise ValueError("Log Serial thiếu dòng sample trong khoảng đã chọn")
    received = Counter(
        row["seq"] for row in ingest_events
        if row.get("event") == "record" and row.get("status") in {"inserted", "duplicate"}
        and in_window(row)
    )
    return {
        "device_id": device,
        "boot_id": boot,
        "outage_start_uptime_ms": start_ms,
        "outage_end_uptime_ms": end_ms,
        "outage_duration_ms": (end_ms - start_ms) % (2**32),
        "first_seq": first,
        "last_seq": last,
        "generated": len(generated),
        "buffer_full_dropped": sum(row.get("buffered") is False for row in generated.values()),
        "received_unique": len(received),
        "lost": len(generated) - len(received),
        "duplicate": sum(count - 1 for count in received.values()),
        "lost_seq": sorted(generated.keys() - received.keys()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-log", type=Path, required=True)
    parser.add_argument("--ingest-log", type=Path, required=True)
    parser.add_argument("--window", type=int, default=1, help="Thứ tự lần ngắt, bắt đầu từ 1")
    args = parser.parse_args()
    try:
        report = analyze(
            list(read_events(args.serial_log, "TH9 ")),
            read_events(args.ingest_log),
            args.window,
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
