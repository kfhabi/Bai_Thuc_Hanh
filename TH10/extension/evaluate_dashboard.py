"""Đánh giá trên SQLite đã dừng ghi hoặc bản sao lưu từ Dashboard (UTC+7)."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from detector import analyze

DB = Path(__file__).resolve().parents[1] / "data" / "greenhouse.db"
OFFSETS = (0.5, -0.5, 1.5, -1.5, 6.5, -6.5)


def votes(row):
    return {"range": row["range_alert"], "ewma": row["status"] == "alert",
            "isolation_forest": row["forest_alert"]}


def evaluate(samples):
    original = analyze(samples)
    # Forest chỉ trả kết quả khi cả ba phương pháp cùng đánh giá được mẫu.
    valid = [i for i, r in enumerate(original) if r["forest_alert"] is not None]
    # Một xung mỗi 12 mẫu, luôn trong dải vật lý. Chỉ sửa bản sao trong RAM.
    replay = [s.copy() for s in samples]
    spikes = {}
    for k, i in enumerate(valid[::12]):
        delta = OFFSETS[k % len(OFFSETS)]
        value = round(replay[i]["temp"] + delta, 2)
        if 0 <= value <= 60:
            replay[i]["temp"] = value
            spikes[i] = delta
    trial = analyze(replay)
    scored = [i for i in valid if trial[i]["forest_alert"] is not None]
    labels = set(spikes).intersection(scored)
    report = {"rows": len(samples), "scored": len(scored), "unlabelled_alerts": {},
              "synthetic_offsets_c": Counter(spikes[i] for i in scored if i in labels),
              "injected_scored": len(labels), "synthetic_metrics": {}}
    for model in ("range", "ewma", "isolation_forest"):
        report["unlabelled_alerts"][model] = sum(votes(original[i])[model] for i in scored)
        alerts = {i for i in scored if votes(trial[i])[model]}
        tp = len(alerts & labels)
        report["synthetic_metrics"][model] = {
            "tp": tp, "fp": len(alerts - labels), "fn": len(labels - alerts),
            "precision": round(tp / len(alerts), 4) if alerts else None,
            "recall": round(tp / len(labels), 4) if labels else None,
            "f1": round(2 * tp / (len(alerts) + len(labels)), 4) if labels else None}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB)
    parser.add_argument("--date", type=date.fromisoformat, default="2026-12-01")
    parser.add_argument("--device", default="node01")
    args = parser.parse_args()
    start = datetime.combine(args.date, time.min, timezone(timedelta(hours=7)))
    ts = int(start.timestamp() * 1000)
    if Path(str(args.db) + "-wal").exists():
        parser.error("Hãy dùng --db với bản sao lưu từ Dashboard để đọc đủ dữ liệu.")
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT ts,boot_id,seq,temp,temp_valid FROM telemetry "
                          "WHERE device_id=? AND ts>=? AND ts<? ORDER BY ts,id",
                          (args.device, ts, ts + 86_400_000))
        samples = [dict(r) for r in rows]
    if not samples:
        parser.error("Không có mẫu cho ngày và thiết bị này.")
    print(json.dumps({"date_vn": args.date.isoformat(), "device": args.device,
                      **evaluate(samples)}, indent=2))
