"""Sao lưu SQLite đang dùng WAL, khôi phục sang DB riêng và đối chiếu với TH5."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "TH5"))
from query_timerange import parse_iso_ms
from th5_common import connect_db, query_rows


def export_database(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(destination)) as target:
            source.backup(target, pages=128)
            # Leave a self-contained file even if the source uses WAL.
            if target.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                raise sqlite3.DatabaseError("Không chuyển được DB đích sang journal DELETE")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def rows_for(connection, device, start, end):
    return [dict(row) for row in query_rows(connection, device, start, end)]


def backup_and_verify(source, backup, restored, device, start, end):
    source, backup, restored = (path.resolve() for path in (source, backup, restored))
    suffixes = ("", "-wal", "-shm", "-journal")
    paths = [Path(str(db) + suffix) for db in (source, backup, restored) for suffix in suffixes]
    if len(set(paths)) != len(paths):
        raise ValueError("Đường dẫn DB gốc, bản sao, DB khôi phục và tệp phụ phải khác nhau")
    for path in paths[len(suffixes):]:
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Đường dẫn đã tồn tại: {path}")

    with closing(connect_db(source, initialize=False)) as original:
        # Pin the pre-backup query and the online backup to the same read snapshot.
        original.execute("BEGIN")
        expected = rows_for(original, device, start, end)
        if not expected:
            raise ValueError("Khoảng đã chọn không có bản ghi để đối chiếu")
        export_database(original, backup)

    with closing(connect_db(backup, initialize=False)) as snapshot:
        export_database(snapshot, restored)

    with closing(connect_db(restored, initialize=False)) as restored_db:
        integrity = [row[0] for row in restored_db.execute("PRAGMA integrity_check")]
        if integrity != ["ok"]:
            raise sqlite3.DatabaseError(f"DB khôi phục không qua kiểm tra toàn vẹn: {integrity}")
        actual = rows_for(restored_db, device, start, end)
    if actual != expected:
        raise sqlite3.DatabaseError("Khóa hoặc giá trị sau khi khôi phục không khớp ảnh chụp gốc")

    encoded = json.dumps(actual, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()
    return {"device_id": device, "start_ms": start, "end_ms": end,
            "rows": len(actual), "row_sha256": hashlib.sha256(encoded).hexdigest(),
            "integrity": "ok", "matched": True,
            "backup": str(backup), "restored": str(restored)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--restore-to", type=Path, required=True)
    parser.add_argument("--device", default="node02")
    parser.add_argument("--start", type=parse_iso_ms, required=True)
    parser.add_argument("--end", type=parse_iso_ms, required=True)
    args = parser.parse_args()
    try:
        result = backup_and_verify(
            args.source, args.backup, args.restore_to, args.device, args.start, args.end,
        )
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
