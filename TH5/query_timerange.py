"""Truy vấn dữ liệu TH05 theo thiết bị và khoảng thời gian, xuất JSON/CSV và vẽ biểu đồ."""

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import time

from th5_common import DEFAULT_DB, connect_db, query_rows

LOCAL_TZ = timezone(timedelta(hours=7))
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def vn_iso(ts_ms: int) -> str:
    return datetime.fromtimestamp(ts_ms / 1000, LOCAL_TZ).isoformat(timespec="milliseconds")


def parse_iso_ms(value: str) -> int:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None or dt.utcoffset() is None:
            raise ValueError("cần kèm múi giờ")
        d = dt - EPOCH
        return d.days * 86_400_000 + d.seconds * 1000 + d.microseconds // 1000
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Dùng định dạng ISO-8601 có múi giờ, vd: 2026-11-09T09:00:00+07:00") from exc


def export_chart(path: Path, rows: list[dict], device_id: str, start_ms: int, end_ms: int):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    metrics = [("temp", "Nhiệt độ", "°C"), ("hum", "Độ ẩm", "%")]
    fig, axes = plt.subplots(len(metrics), 1, figsize=(11, 6), sharex=True, constrained_layout=True)
    dates = [datetime.fromtimestamp(r["ts"] / 1000, LOCAL_TZ) for r in rows]

    for ax, (field, label, unit) in zip(axes, metrics):
        vals, bad_x, bad_y, miss_x = [], [], [], []
        for dt, r in zip(dates, rows):
            v = r.get(field)
            finite = isinstance(v, (int, float)) and math.isfinite(v)
            ok = finite and bool(r.get(f"{field}_valid"))
            vals.append(v if ok else float("nan"))
            if not finite:
                miss_x.append(dt)
            elif not ok:
                bad_x.append(dt); bad_y.append(v)
        if any(math.isfinite(v) for v in vals):
            ax.plot(dates, vals, ".-", linewidth=1.2, markersize=4, label="Hợp lệ")
        if bad_x:
            ax.scatter(bad_x, bad_y, color="firebrick", marker="x", s=45, label="Ngoài dải / nghi ngờ", zorder=3)
        if miss_x:
            ax.plot(miss_x, [0.05] * len(miss_x), "|", markersize=10, color="darkorange",
                    transform=ax.get_xaxis_transform(), label="Thiếu số đo (null)")
        ax.set_ylabel(f"{label} ({unit})")
        ax.grid(True, alpha=0.25)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="best")

    axes[-1].set_xlim(datetime.fromtimestamp(start_ms / 1000, LOCAL_TZ),
                      datetime.fromtimestamp(end_ms / 1000, LOCAL_TZ))
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%d/%m\n%H:%M:%S", tz=LOCAL_TZ))
    axes[-1].set_xlabel("Thời gian nhận trên PC (UTC+07:00)")
    fig.suptitle(f"TH05 — {device_id} ({len(rows)} bản ghi)")
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--device", default="node01")
    parser.add_argument("--start", type=parse_iso_ms)
    parser.add_argument("--end", type=parse_iso_ms)
    parser.add_argument("--last-minutes", type=float, default=60.0)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if (args.start is None) != (args.end is None):
        parser.error("Phải truyền đồng thời cả --start và --end")
    if args.start is not None:
        start_ms, end_ms = args.start, args.end
    else:
        end_ms = time.time_ns() // 1_000_000
        start_ms = end_ms - int(args.last_minutes * 60_000)

    conn = connect_db(args.db, initialize=False)
    try:
        rows = [dict(r) for r in query_rows(conn, args.device, start_ms, end_ms)]
    finally:
        conn.close()

    mode = "w" if args.overwrite else "x"
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        fields = list(rows[0].keys()) + ["ts_vn"] if rows else ["id", "device_id", "ts", "ts_vn"]
        with args.csv.open(mode, encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in rows:
                w.writerow({**r, "ts_vn": vn_iso(r["ts"])})
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        with args.json.open(mode, encoding="utf-8") as f:
            json.dump({"device_id": args.device, "start_ms": start_ms, "end_ms": end_ms, "rows": rows},
                      f, ensure_ascii=False, sort_keys=True, indent=2)
            f.write("\n")
    if args.chart:
        export_chart(args.chart, rows, args.device, start_ms, end_ms)

    print(json.dumps({"device_id": args.device, "start_vn": vn_iso(start_ms),
                      "end_vn": vn_iso(end_ms), "row_count": len(rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
