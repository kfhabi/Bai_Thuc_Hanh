"""Phân tích nhiệt độ theo thứ tự thời gian của một trạm, chỉ phục vụ giám sát."""

from bisect import bisect_right
from functools import lru_cache
from math import isfinite
from random import Random

THRESHOLD_C = 1.2  # max(1.2, mean(|e|) + 3σ) trên tập huấn luyện ≈ max(1.2, 0.0585)
FOREST_THRESHOLD = 0.75
MAX_GAP_MS = 30_000

# TH10/data/greenhouse.db, node01, 28 và 30/11/2026 giờ VN, giữ riêng 01/12.
# SELECT ts,boot_id,seq,temp,temp_valid FROM telemetry WHERE device_id='node01'
# AND date(ts/1000,'unixepoch','+7 hours') IN ('2026-11-28','2026-11-30') ORDER BY ts,id
# Đếm round(residual_c * 100) khác null từ analyze(rows), các ô -10..10 (3.029 mẫu).
_COUNTS = (9, 12, 5, 14, 14, 17, 21, 30, 32, 42, 2601, 54, 38, 31, 21, 19, 16, 15, 11, 10, 17)


def _c(n):
    """Chiều dài đường đi bổ sung kỳ vọng cho lá có n mẫu."""
    return 2 * sum(1 / k for k in range(1, n)) - 2 * (n - 1) / n


def _fit_forest():
    rng = Random(3069)
    reference = [i / 100 for i, count in enumerate(_COUNTS, -10) for _ in range(count)]

    def tree(xs, depth=0):
        if depth == 8 or xs[0] == xs[-1]:  # log2(256)
            return depth + _c(len(xs))
        cut = xs[0] + rng.random() * (xs[-1] - xs[0])
        j = bisect_right(xs, cut)
        return cut, tree(xs[:j], depth + 1), tree(xs[j:], depth + 1)

    # Chỉ khi huấn luyện, trải đều trong nửa bước lượng tử 0,1 °C để tách các giá trị trùng.
    return [tree(sorted(x + rng.uniform(-0.05, 0.05) for x in rng.sample(reference, 256)))
            for _ in range(64)]


_FOREST = _fit_forest()
_NORMALIZER = len(_FOREST) * _c(256)


@lru_cache(maxsize=1024)
def _score(residual):
    total = 0.0
    for node in _FOREST:
        while isinstance(node, tuple):
            cut, left, right = node
            node = left if residual <= cut else right
        total += node
    return round(2 ** (-total / _NORMALIZER), 4)


def analyze(samples: list[dict]) -> list[dict]:
    """Trả một kết quả cho từng mẫu. Isolation Forest chỉ dùng để đối chiếu."""
    results = []
    level = previous = None
    shift = []
    for row in samples:
        result = dict(status="invalid", expected_c=None, residual_c=None, threshold_c=THRESHOLD_C,
                      forest_score=None, forest_alert=None, range_alert=None)
        results.append(result)
        temp = row.get("temp")
        if not row.get("temp_valid") or type(temp) not in (int, float) or not isfinite(temp):
            shift.clear()
            continue

        if (previous is None or row.get("boot_id") != previous.get("boot_id")
                or not 0 <= row["ts"] - previous["ts"] <= MAX_GAP_MS
                or row["seq"] <= previous["seq"]):
            level = None
            shift.clear()
        previous = row
        result["range_alert"] = not 0 <= temp <= 60
        if result["range_alert"]:
            result["status"] = "alert"
            shift.clear()
            continue
        if level is None:
            result["status"] = "warming"
            level = temp
            continue

        residual = round(temp - level, 4)
        score = _score(residual)
        alert = abs(residual) > THRESHOLD_C
        result.update(status="alert" if alert else "normal", expected_c=round(level, 4),
                      residual_c=residual, forest_score=score, forest_alert=score >= FOREST_THRESHOLD)
        if not alert:
            level = 0.3 * temp + 0.7 * level
            shift.clear()
        else:
            # Bỏ qua xung đơn. Học lại sau 3 mẫu liên tiếp cùng mức mới (±0,3 °C).
            if shift and round(abs(temp - shift[0]), 4) > 0.3:
                shift.clear()
            shift.append(temp)
            if len(shift) == 3:
                level = sum(shift) / len(shift)
                shift.clear()
    return results
