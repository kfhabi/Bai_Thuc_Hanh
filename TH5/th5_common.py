"""Kiểm tra bản ghi telemetry MQTT và lưu bền vào SQLite WAL (TH05)."""

import hashlib
import json
import math
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "data" / "telemetry.db"
MAX_INT64 = 2**63 - 1
RAIN_COLS = ("rain", "rain_unit", "rain_valid")


class ValidationError(ValueError):
    """Bản ghi không khớp schema telemetry."""


def _int(val, name: str, minimum: int = 0) -> int:
    if type(val) is not int or not (minimum <= val <= MAX_INT64):
        raise ValidationError(f"{name} phải là số nguyên >= {minimum}")
    return val


def _str(val, name: str) -> str:
    if not isinstance(val, str) or not val.strip() or len(val) > 128:
        raise ValidationError(f"{name} phải là chuỗi khác rỗng (<= 128 ký tự)")
    try:
        val.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValidationError(f"{name} sai UTF-8") from exc
    return val


def _metric(payload: dict, key: str, unit: str, low: float, high: float, reasons: list):
    val, flag = payload[key], payload[f"{key}_valid"]
    if type(flag) is not bool or payload[f"{key}_unit"] != unit:
        raise ValidationError(f"Sai kiểu {key}_valid hoặc đơn vị {key}_unit != {unit!r}")
    if val is None:
        if flag:
            raise ValidationError(f"{key}=null bắt buộc {key}_valid=false")
        reasons.append(f"{key}:missing")
        return None, False
    if key == "rain":
        _int(val, key, minimum=-MAX_INT64 - 1)
    else:
        if type(val) not in (int, float):
            raise ValidationError(f"{key} phải là số hữu hạn hoặc null")
        try:
            val = float(val)
        except OverflowError as exc:
            raise ValidationError(f"{key} tràn miền REAL") from exc
        if not math.isfinite(val):
            raise ValidationError(f"{key} không hữu hạn")
    if not flag:
        reasons.append(f"{key}:sender_invalid")
    if not (low <= val <= high):
        flag = False  # Đánh dấu nghi ngờ ngoài dải, giữ nguyên giá trị số gốc.
        reasons.append(f"{key}:out_of_range")
    return val, flag


def validate_payload(raw: bytes | str) -> dict:
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValidationError("Payload không phải UTF-8") from exc
    if not isinstance(raw, str):
        raise ValidationError("Payload phải là chuỗi JSON")
    try:
        payload = json.loads(raw, parse_constant=lambda c: (_ for _ in ()).throw(ValidationError(f"Số không hữu hạn: {c}")))
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (ValueError, RecursionError) as exc:
        raise ValidationError(f"JSON không hợp lệ: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValidationError("Payload phải là JSON object")

    req = {"device_id", "seq", "uptime", "temp", "hum", "temp_unit", "hum_unit", "temp_valid", "hum_valid"}
    missing = sorted(req - payload.keys())
    if missing:
        raise ValidationError("Thiếu trường bắt buộc: " + ", ".join(missing))

    rec = {
        "device_id": _str(payload["device_id"], "device_id"),
        "seq": _int(payload["seq"], "seq", minimum=1),
        "uptime": _int(payload["uptime"], "uptime", minimum=0),
        "boot_id": _str(payload["boot_id"], "boot_id") if "boot_id" in payload else None,
        "rain": None, "rain_unit": None, "rain_valid": None,
    }
    metrics = [("temp", "C", -40, 100), ("hum", "%", 0, 100)]
    if set(RAIN_COLS) & payload.keys():
        if not set(RAIN_COLS).issubset(payload.keys()):
            raise ValidationError("Thiếu đủ bộ trường rain/rain_unit/rain_valid")
        metrics.append(("rain", "binary", 0, 1))

    reasons = []
    for k, unit, lo, hi in metrics:
        rec[k], rec[f"{k}_valid"] = _metric(payload, k, unit, lo, hi, reasons)
        rec[f"{k}_unit"] = unit

    rec["quality_reason"] = ";".join(reasons)
    rec["raw_json"] = raw
    rec["payload_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return rec


def connect_db(path=DEFAULT_DB, *, initialize: bool = True) -> sqlite3.Connection:
    db_path = Path(path).expanduser().resolve()
    if initialize:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=5)
    else:
        if not db_path.is_file():
            raise FileNotFoundError(f"Không tìm thấy DB: {db_path}")
        conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    if initialize:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.executescript((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
        cols = {r[1] for r in conn.execute("PRAGMA table_info(telemetry)")}
        for col, ddl in (("rain", "INTEGER"), ("rain_unit", "TEXT"), ("rain_valid", "INTEGER")):
            if col not in cols:
                conn.execute(f"ALTER TABLE telemetry ADD COLUMN {col} {ddl}")
    return conn


def insert_record(conn: sqlite3.Connection, record: dict, *, received_at_ms: int, dedup_window_ms: int = 30000) -> str:
    _int(received_at_ms, "received_at_ms")
    _int(dedup_window_ms, "dedup_window_ms")
    if record["boot_id"] is None and dedup_window_ms:
        dup = conn.execute(
            "SELECT 1 FROM telemetry WHERE device_id=? AND payload_hash=? AND ts>=? AND ts<=? LIMIT 1",
            (record["device_id"], record["payload_hash"], max(0, received_at_ms - dedup_window_ms), received_at_ms),
        ).fetchone()
        if dup:
            return "duplicate"
    cols = ("device_id", "ts", "seq", "uptime", "boot_id", "temp", "hum", "temp_unit", "hum_unit",
            "temp_valid", "hum_valid", "quality_reason", "raw_json", "payload_hash", *RAIN_COLS)
    cur = conn.execute(
        f"INSERT INTO telemetry ({','.join(cols)}) VALUES ({','.join(':' + c for c in cols)}) "
        "ON CONFLICT(device_id, boot_id, seq) WHERE boot_id IS NOT NULL DO NOTHING",
        {**record, "ts": received_at_ms},
    )
    conn.commit()
    return "inserted" if cur.rowcount else "duplicate"


def query_rows(conn: sqlite3.Connection, device_id: str, start_ms: int, end_ms: int) -> list:
    _str(device_id, "device_id")
    _int(start_ms, "start_ms")
    _int(end_ms, "end_ms")
    if start_ms >= end_ms:
        raise ValueError("start_ms phải nhỏ hơn end_ms")
    return conn.execute(
        "SELECT * FROM telemetry WHERE device_id=? AND ts>=? AND ts<? ORDER BY ts, id",
        (device_id, start_ms, end_ms),
    ).fetchall()
