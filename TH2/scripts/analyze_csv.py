"""Phân tích CSV mẫu của TH02, đối chiếu MA5 và vẽ biểu đồ trước/sau lọc."""
from __future__ import annotations
import argparse
from collections import deque
import csv
import json
import math
from pathlib import Path
import statistics


def analyze_csv(path: Path, period_ms: int | None = None):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("CSV không có dữ liệu mẫu")

    gaps = [(int(b["t_ms"]) - int(a["t_ms"])) & 0xFFFFFFFF for a, b in zip(rows, rows[1:])]
    if period_ms is None:
        period_ms = 2000 if (not gaps or statistics.median(gaps) < 2500) else 3000

    t_win, h_win = deque(maxlen=5), deque(maxlen=5)
    temps, hums, t_ma5, h_ma5 = [], [], [], []
    mismatches, error_reasons, valid_count = [], {}, 0

    for r in rows:
        seq = int(r["seq"])
        if r["valid"] != "1":
            if r["temp_c"] or r["rh_pct"]:
                raise ValueError(f"Mẫu lỗi seq={seq} không được chứa số đo giả")
            reason = r["error"] or "unspecified"
            error_reasons[reason] = error_reasons.get(reason, 0) + 1
            t = h = ft = fh = math.nan
        else:
            t, h = float(r["temp_c"]), float(r["rh_pct"])
            valid_count += 1
            t_win.append(t)
            h_win.append(h)
            ft = statistics.mean(t_win) if len(t_win) == 5 else math.nan
            fh = statistics.mean(h_win) if len(h_win) == 5 else math.nan

        for col, exp in (("temp_ma5", ft), ("rh_ma5", fh)):
            cell = r[col].strip()
            obs = float(cell) if cell else math.nan
            if (math.isnan(exp) and cell) or (math.isfinite(exp) and (not math.isfinite(obs) or abs(obs - exp) > 0.025)):
                mismatches.append({"seq": seq, "column": col})

        temps.append(t); hums.append(h); t_ma5.append(ft); h_ma5.append(fh)

    elapsed = [0.0]
    for g in gaps:
        elapsed.append(elapsed[-1] + g / 1000.0)

    summary = {
        "boot_id": rows[0]["boot_id"],
        "session_id": rows[0]["session_id"],
        "mode": rows[0]["mode"],
        "samples": len(rows),
        "valid": valid_count,
        "errors": len(rows) - valid_count,
        "error_reasons": error_reasons,
        "configured_period_ms": period_ms,
        "mean_interval_ms": statistics.mean(gaps) if gaps else None,
        "min_interval_ms": min(gaps) if gaps else None,
        "max_interval_ms": max(gaps) if gaps else None,
        "max_absolute_period_error_ms": max(abs(g - period_ms) for g in gaps) if gaps else None,
        "ma5_mismatches": mismatches,
    }
    return summary, (elapsed, temps, hums, t_ma5, h_ma5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("figures"))
    parser.add_argument("--period-ms", type=int)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()

    summary, series = analyze_csv(args.csv_path, args.period_ms)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.out_dir / f"{args.csv_path.stem}-summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))

    if args.summary_only:
        return

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    x, t, h, tm, hm = series
    for name, raw, filt, unit in (("temperature", t, tm, "Temperature (°C)"), ("humidity", h, hm, "Humidity (%RH)")):
        fig, ax = plt.subplots(figsize=(10, 4.5), constrained_layout=True)
        ax.plot(x, raw, label="Raw", color="#677b93", marker=".", linewidth=1)
        ax.plot(x, filt, label="MA5 (valid samples)", color="#008579", linewidth=2)
        ax.set(xlabel="Time since first sample (s)", ylabel=unit, title=f"TH02 / {summary['mode']} / {summary['session_id']}")
        ax.grid(alpha=0.2)
        ax.legend()
        out = args.out_dir / f"{args.csv_path.stem}-{name}.png"
        fig.savefig(out, dpi=180)
        plt.close(fig)
        print(f"Saved: {out}")


if __name__ == "__main__":
    main()
