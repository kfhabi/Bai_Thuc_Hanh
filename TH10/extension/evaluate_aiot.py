"""Minh chứng khả thi ban đầu hướng AIoT (Mục 5.2 — TH10):
1. Dự báo ngắn hạn nhiệt độ/độ ẩm nhà kính (EWMA tối ưu tham số trên tập Train theo thời gian vs Baseline Persistence y_hat(t+1)=y(t)).
2. Phát hiện bất thường đột biến cảm biến (Residual Threshold huấn luyện trên Train vs Kiểm tra dải tĩnh [0, 60]°C),
   tách bạch rõ dữ liệu đo thật trên mô hình nhà kính và ca tiêm nhiễu đơn mẫu có gắn nhãn kiểm thử.
"""

import csv
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3

VN_TZ = timezone(timedelta(hours=7))
EXT_DIR = Path(__file__).resolve().parent
REPO = EXT_DIR.parents[1]
SOURCE_DB = REPO / "TH5" / "data" / "telemetry.db"
CSV_PATH = EXT_DIR / "greenhouse_dataset.csv"
RESULTS_PATH = EXT_DIR / "results.json"


def export_if_db_exists():
    if not SOURCE_DB.exists():
        return
    conn = sqlite3.connect(SOURCE_DB)
    rows = conn.execute(
        "SELECT device_id, ts, boot_id, seq, temp, hum, temp_valid, hum_valid, quality_reason "
        "FROM telemetry ORDER BY ts ASC, id ASC"
    ).fetchall()
    conn.close()
    if not rows:
        return
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "device_id", "ts_ms", "iso_vn", "boot_id", "seq",
            "temp_c", "hum_pct", "temp_valid", "hum_valid", "quality_reason",
        ])
        for dev, ts, boot, seq, temp, hum, tv, hv, qr in rows:
            iso_vn = datetime.fromtimestamp(ts / 1000.0, tz=VN_TZ).isoformat(timespec="milliseconds")
            writer.writerow([dev, ts, iso_vn, boot or "", seq, temp, hum, tv, hv, qr])


def load_series(device_id: str):
    out = []
    with CSV_PATH.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["device_id"] == device_id and row["temp_valid"] == "1" and row["hum_valid"] == "1":
                out.append({
                    "ts_ms": int(row["ts_ms"]),
                    "iso_vn": row["iso_vn"],
                    "temp": float(row["temp_c"]),
                    "hum": float(row["hum_pct"]),
                })
    return out


def ewma_predictions(values: list[float], alpha: float) -> list[float]:
    """Trả về chuỗi dự báo một bước trước y_hat[t] chỉ dùng dữ liệu <= t-1."""
    preds = [values[0]]
    level = values[0]
    for idx in range(1, len(values)):
        preds.append(level)
        level = alpha * values[idx] + (1.0 - alpha) * level
    return preds


def metrics(actual: list[float], pred: list[float]) -> dict:
    n = len(actual)
    abs_err = [abs(a - p) for a, p in zip(actual, pred)]
    sq_err = [(a - p) ** 2 for a, p in zip(actual, pred)]
    return {
        "n_test": n,
        "mae": round(sum(abs_err) / n, 4),
        "rmse": round(math.sqrt(sum(sq_err) / n), 4),
    }


def evaluate_forecast(series: list[dict], key: str) -> dict:
    vals = [r[key] for r in series]
    split = int(len(vals) * 0.7)
    # Chia строго theo thời gian: [0 .. split-1] là Train, [split .. N-1] là Test.
    best_alpha = 0.2
    best_train_rmse = float("inf")
    for step in range(1, 20):
        alpha = round(step * 0.05, 2)
        p_train = ewma_predictions(vals[:split], alpha)
        m_tr = metrics(vals[1:split], p_train[1:])
        if m_tr["rmse"] < best_train_rmse:
            best_train_rmse = m_tr["rmse"]
            best_alpha = alpha

    # Chạy dự báo cuốn chiếu trên toàn chuỗi với alpha đã cố định từ Train, chỉ chấm trên lát cắt Test.
    full_ewma = ewma_predictions(vals, best_alpha)
    persistence = [vals[0]] + vals[:-1]

    y_test = vals[split:]
    ewma_test = full_ewma[split:]
    pers_test = persistence[split:]

    return {
        "train_samples": split,
        "test_samples": len(y_test),
        "train_window_vn": [series[0]["iso_vn"], series[split - 1]["iso_vn"]],
        "test_window_vn": [series[split]["iso_vn"], series[-1]["iso_vn"]],
        "selected_alpha_on_train": best_alpha,
        "baseline_persistence_test": metrics(y_test, pers_test),
        "proposed_ewma_test": metrics(y_test, ewma_test),
    }


def evaluate_anomaly_detector(series: list[dict]) -> dict:
    """So sánh bộ lọc phần dư EWMA với kiểm dải tĩnh [0, 60]°C của TH5."""
    vals = [r["temp"] for r in series]
    split = int(len(vals) * 0.7)
    train_vals = vals[:split]
    test_vals = vals[split:]

    preds = ewma_predictions(train_vals, 0.3)
    residuals = [abs(a - p) for a, p in zip(train_vals[1:], preds[1:])]
    mean_res = sum(residuals) / len(residuals)
    std_res = math.sqrt(sum((r - mean_res) ** 2 for r in residuals) / len(residuals))
    # Ngưỡng phần dư học từ Train, có sàn tối thiểu 1.2°C theo độ phân giải lượng tử hóa của DHT11.
    threshold_c = round(max(mean_res + 3.0 * std_res, 1.2), 4)

    # 1. Đánh giá báo động giả (False Positive) trên dữ liệu ĐO THẬT tập Test (không chỉnh sửa)
    level = train_vals[-1]
    real_fp_ewma = 0
    real_fp_static = 0
    for y in test_vals:
        if not (0.0 <= y <= 60.0):
            real_fp_static += 1
        if abs(y - level) > threshold_c:
            real_fp_ewma += 1
        else:
            level = 0.3 * y + 0.7 * level

    # 2. Đánh giá khả năng chặn xung nhiễu đơn mẫu (TÁCH RIÊNG ca mô phỏng nhiễu +5.5°C/+6.5°C/+8.0°C trong dải [0,60]°C)
    # Các xung này nằm trong [0, 60]°C nên vượt qua kiểm dải tĩnh và vượt ngưỡng 32°C của TH7 nếu không lọc!
    injected_offsets = [5.5, 6.5, 8.0]
    caught_static = 0
    caught_ewma = 0
    for idx, delta in enumerate(injected_offsets):
        base_idx = min(idx * 4 + 2, len(test_vals) - 1)
        spiked_temp = round(test_vals[base_idx] + delta, 2)
        ref_level = test_vals[max(0, base_idx - 1)]
        if not (0.0 <= spiked_temp <= 60.0):
            caught_static += 1
        if abs(spiked_temp - ref_level) > threshold_c:
            caught_ewma += 1

    return {
        "learned_residual_threshold_c": threshold_c,
        "real_hardware_test_samples": len(test_vals),
        "false_alarms_on_real_test": {
            "baseline_static_range_0_60C": real_fp_static,
            "proposed_ewma_residual_gate": real_fp_ewma,
        },
        "synthetic_in_range_spike_test_separate": {
            "note": "Ca mô phỏng tách riêng khỏi số đo thật: cộng xung đơn mẫu +5.5/+6.5/+8.0°C (lên ~32.5..35.0°C, vẫn nằm trong [0,60]°C).",
            "injected_spikes": len(injected_offsets),
            "detected_by_static_range_0_60C": caught_static,
            "detected_by_ewma_residual_gate": caught_ewma,
        },
    }


def main():
    export_if_db_exists()
    n1 = load_series("node01")
    n2 = load_series("node02")
    combined_count = len(n1) + len(n2)
    report = {
        "generated_at_vn": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        "dataset_file": CSV_PATH.name,
        "total_valid_greenhouse_samples": combined_count,
        "node01_samples": len(n1),
        "node02_samples": len(n2),
        "node01_temp_forecast": evaluate_forecast(n1, "temp"),
        "node01_hum_forecast": evaluate_forecast(n1, "hum"),
        "node02_hum_forecast": evaluate_forecast(n2, "hum"),
        "node01_spike_anomaly_detection": evaluate_anomaly_detector(n1),
    }
    RESULTS_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
