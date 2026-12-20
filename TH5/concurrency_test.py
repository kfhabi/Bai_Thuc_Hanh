"""Đo ảnh hưởng của truy vấn đọc nặng song song lên độ trễ ghi SQLite WAL (TH05)."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import multiprocessing as mp
from pathlib import Path
import statistics
import time

from th5_common import DEFAULT_DB, connect_db


def heavy_reader(db_path: str, stop_ev, out_q):
    conn = connect_db(db_path, initialize=False)
    n, errs, total_ms, max_ms = 0, 0, 0.0, 0.0
    try:
        while not stop_ev.is_set():
            t0 = time.perf_counter()
            try:
                conn.execute(
                    "SELECT device_id, AVG(CASE WHEN temp_valid=1 THEN temp END), "
                    "AVG(CASE WHEN hum_valid=1 THEN hum END), COUNT(*) FROM telemetry GROUP BY device_id"
                ).fetchall()
                dt = (time.perf_counter() - t0) * 1000
                n += 1; total_ms += dt; max_ms = max(max_ms, dt)
            except Exception:
                errs += 1
                stop_ev.wait(0.02)
    finally:
        conn.close()
        out_q.put({"query_count": n, "query_errors": errs,
                   "query_latency_mean_ms": (total_ms / n) if n else None,
                   "query_latency_max_ms": max_ms if n else None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--ingest-log", type=Path, required=True)
    parser.add_argument("--mode", choices=("baseline", "loaded"), required=True)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    conn = connect_db(args.db, initialize=False)
    rows_start = conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
    conn.close()

    log_f = args.ingest_log.open("r", encoding="utf-8")
    log_f.seek(0, 2)  # Chỉ đo các bản ghi mới phát sinh trong cửa sổ thí nghiệm.

    ctx = mp.get_context("spawn")
    stop_ev, out_q = ctx.Event(), ctx.Queue()
    worker = None
    if args.mode == "loaded":
        worker = ctx.Process(target=heavy_reader, args=(str(args.db.resolve()), stop_ev, out_q), daemon=True)
        worker.start()

    counts, latencies = Counter(), []
    t0 = time.perf_counter()
    started_at = datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="milliseconds")
    try:
        while time.perf_counter() - t0 < args.seconds:
            line = log_f.readline()
            if not line:
                time.sleep(0.05)
                continue
            ev = json.loads(line)
            if ev.get("event") == "record":
                st = ev.get("status", "unknown")
                counts[st] += 1
                if st == "inserted" and isinstance(ev.get("latency_ms"), (int, float)):
                    latencies.append(float(ev["latency_ms"]))
    finally:
        elapsed = time.perf_counter() - t0
        stop_ev.set()
        log_f.close()

    q_stats = {"query_count": 0, "query_errors": 0}
    if worker:
        worker.join(timeout=5)
        if not out_q.empty():
            q_stats = out_q.get()

    conn = connect_db(args.db, initialize=False)
    rows_end = conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
    conn.close()

    ordered = sorted(latencies)
    p95 = ordered[int(0.95 * (len(ordered) - 1))] if ordered else None
    report = {
        "mode": args.mode,
        "started_at": started_at,
        "duration_seconds": round(elapsed, 3),
        "rows_at_start": rows_start,
        "rows_at_end": rows_end,
        "record_statuses": dict(counts),
        "latency_samples": len(latencies),
        "latency_mean_ms": round(statistics.fmean(latencies), 3) if latencies else None,
        "latency_p95_ms": round(p95, 3) if p95 is not None else None,
        "latency_max_ms": round(max(latencies), 3) if latencies else None,
        "queries": q_stats,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w" if args.overwrite else "x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
