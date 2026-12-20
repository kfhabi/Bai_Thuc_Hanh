"""Unit test kiểm dữ liệu đầu vào, xử lý null/ngoài dải và lưu bền SQLite WAL (TH05)."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from th5_common import ValidationError, connect_db, insert_record, query_rows, validate_payload


def make_payload(**updates) -> str:
    base = {
        "device_id": "node01", "seq": 1, "uptime": 3,
        "temp": 29, "hum": 70, "temp_unit": "C", "hum_unit": "%",
        "temp_valid": True, "hum_valid": True,
    }
    base.update(updates)
    return json.dumps(base)


class Th5CoreTests(unittest.TestCase):
    def test_null_preserved_and_zero_valid(self):
        row = validate_payload(make_payload(temp=None, temp_valid=False, hum=0))
        self.assertIsNone(row["temp"])
        self.assertFalse(row["temp_valid"])
        self.assertEqual(row["hum"], 0.0)
        self.assertTrue(row["hum_valid"])

    def test_out_of_range_flagged_without_altering_value(self):
        row = validate_payload(make_payload(temp=150))
        self.assertEqual(row["temp"], 150.0)
        self.assertFalse(row["temp_valid"])
        self.assertIn("temp:out_of_range", row["quality_reason"])

    def test_malformed_schema_rejected(self):
        for bad in ({"temp": True}, {"temp": "29"}, {"seq": 0}, {"uptime": -1},
                    {"temp": None, "temp_valid": True}, {"hum_unit": "C"}):
            with self.assertRaises(ValidationError):
                validate_payload(make_payload(**bad))
        for raw in ('{"device_id":"node01"}', "[]", "{bad", b"\xff"):
            with self.assertRaises(ValidationError):
                validate_payload(raw)

    def test_persistence_dedup_and_readonly_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "telemetry.db"
            conn = connect_db(db)
            self.assertEqual(insert_record(conn, validate_payload(make_payload(boot_id="b1", seq=1)), received_at_ms=1000), "inserted")
            self.assertEqual(insert_record(conn, validate_payload(make_payload(boot_id="b1", seq=1, temp=31)), received_at_ms=2000), "duplicate")
            self.assertEqual(insert_record(conn, validate_payload(make_payload(boot_id="b2", seq=1)), received_at_ms=3000), "inserted")
            before = [dict(r) for r in query_rows(conn, "node01", 500, 3500)]
            conn.close()

            ro = connect_db(db, initialize=False)
            after = [dict(r) for r in query_rows(ro, "node01", 500, 3500)]
            ro.close()
            self.assertEqual(before, after)
            self.assertEqual(len(after), 2)


if __name__ == "__main__":
    unittest.main()
