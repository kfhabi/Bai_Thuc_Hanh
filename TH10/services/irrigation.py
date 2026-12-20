"""Daily irrigation at the edge, using the existing TH10 command and safety path."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import logging
import re
import sqlite3
import time

from rule.rule_engine import RuleEngine
from th5_common import connect_db

VN_TZ = timezone(timedelta(hours=7))
MAX_LATENESS_SEC = 15


def wall_now():
    return datetime.now(VN_TZ)


def stamp(value):
    return value.astimezone(VN_TZ).isoformat(timespec="seconds")


def next_daily(hhmm, now):
    hour, minute = map(int, hhmm.split(":"))
    due = now.astimezone(VN_TZ).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return stamp(due if due > now else due + timedelta(days=1))


class ScheduleStore:
    def __init__(self, path, now):
        self.path = path
        with closing(connect_db(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS irrigation_schedules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL UNIQUE,
                    duration_sec INTEGER NOT NULL CHECK(duration_sec BETWEEN 3 AND 300),
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)), next_due TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS irrigation_runs (
                    id INTEGER PRIMARY KEY, schedule_id INTEGER NOT NULL, scheduled_at TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL, status TEXT NOT NULL, reason TEXT,
                    cmd_id TEXT, stop_cmd_id TEXT, started_at TEXT, finished_at TEXT,
                    UNIQUE(schedule_id, scheduled_at)
                );
                CREATE TABLE IF NOT EXISTS irrigation_settings (
                    id INTEGER PRIMARY KEY CHECK(id = 1), schedule_mode INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO irrigation_settings VALUES (1, 0);
            """)
            # A crash can occur between committing a claim, publishing and receiving ACK.
            # Never replay such an occurrence; firmware retains its own time limit.
            db.execute("UPDATE irrigation_runs SET status='interrupted', reason='hub_restart', finished_at=? "
                       "WHERE status IN ('claimed', 'pending', 'running')", (stamp(now),))

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=0.5)
        db.row_factory = sqlite3.Row
        return db

    def mode_enabled(self):
        with closing(self._connect()) as db:
            return bool(db.execute("SELECT schedule_mode FROM irrigation_settings WHERE id=1").fetchone()[0])

    def set_mode(self, enabled):
        with closing(self._connect()) as db, db:
            db.execute("UPDATE irrigation_settings SET schedule_mode=? WHERE id=1", (int(enabled),))

    def snapshot(self):
        with closing(self._connect()) as db:
            schedules = [dict(r, enabled=bool(r["enabled"])) for r in db.execute(
                "SELECT * FROM irrigation_schedules ORDER BY time")]
            runs = [dict(r) for r in db.execute("SELECT * FROM irrigation_runs ORDER BY scheduled_at DESC, id DESC LIMIT 50")]
        return {"schedules": schedules, "history": runs, "timezone": "Asia/Ho_Chi_Minh"}

    def mutate(self, body, now):
        action = body.get("action")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if action == "add":
                hhmm, duration = body.get("time"), body.get("duration_sec")
                if not isinstance(hhmm, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hhmm):
                    raise ValueError("Giờ tưới phải theo định dạng HH:MM")
                if type(duration) is not int or not 3 <= duration <= 300:
                    raise ValueError("Thời gian tưới phải là số nguyên từ 3 đến 300 giây")
                if db.execute("SELECT COUNT(*) FROM irrigation_schedules").fetchone()[0] >= 24:
                    raise ValueError("Tối đa 24 lịch tưới")
                if db.execute("SELECT 1 FROM irrigation_schedules WHERE time=?", (hhmm,)).fetchone():
                    raise ValueError("Giờ tưới này đã tồn tại")
                db.execute("INSERT INTO irrigation_schedules(time, duration_sec, next_due) VALUES (?, ?, ?)",
                           (hhmm, duration, next_daily(hhmm, now)))
            elif action in ("remove", "set_enabled"):
                sid = body.get("id")
                row = db.execute("SELECT * FROM irrigation_schedules WHERE id=?", (sid,)).fetchone() if type(sid) is int else None
                if row is None:
                    raise ValueError("Lịch tưới không tồn tại")
                if action == "remove":
                    db.execute("DELETE FROM irrigation_schedules WHERE id=?", (sid,))
                else:
                    enabled = body.get("enabled")
                    if type(enabled) is not bool:
                        raise ValueError("enabled phải là true hoặc false")
                    if enabled != bool(row["enabled"]):
                        db.execute("UPDATE irrigation_schedules SET enabled=?, next_due=? WHERE id=?",
                                   (int(enabled), next_daily(row["time"], now), sid))
            else:
                raise ValueError("Thao tác lịch tưới không hợp lệ")
        return self.snapshot()

    def claim_due(self, now):
        with closing(self._connect()) as db, db:
            query = "SELECT * FROM irrigation_schedules WHERE enabled=1 AND next_due<=? ORDER BY next_due, id LIMIT 1"
            args = (stamp(now),)
            if db.execute(query, args).fetchone() is None:
                return None
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(query, args).fetchone()
            if row is None:
                return None
            due = row["next_due"]
            db.execute("UPDATE irrigation_schedules SET next_due=? WHERE id=?",
                       (stamp(datetime.fromisoformat(due) + timedelta(days=1)), row["id"]))
            cur = db.execute("INSERT OR IGNORE INTO irrigation_runs(schedule_id, scheduled_at, duration_sec, status) "
                             "VALUES (?, ?, ?, 'claimed')", (row["id"], due, row["duration_sec"]))
            if cur.rowcount:
                return {"id": cur.lastrowid, "schedule_id": row["id"], "scheduled_at": due,
                        "duration_sec": row["duration_sec"]}

    def mark(self, run_id, status, reason=None, *, cmd_id=None, stop_cmd_id=None, started_at=None, finished_at=None):
        with closing(self._connect()) as db, db:
            db.execute("UPDATE irrigation_runs SET status=?, reason=?, cmd_id=COALESCE(?,cmd_id), "
                       "stop_cmd_id=COALESCE(?,stop_cmd_id), started_at=COALESCE(?,started_at), "
                       "finished_at=COALESCE(?,finished_at) WHERE id=?",
                       (status, reason, cmd_id, stop_cmd_id, started_at, finished_at, run_id))


class IrrigationPolicy(RuleEngine):
    def __init__(self, db, clock=wall_now, monotonic=time.monotonic):
        super().__init__()
        self.clock, self.monotonic = clock, monotonic
        self.store = ScheduleStore(db, clock())
        if self.store.mode_enabled():
            self.mode = "schedule"
        self.active = None
        self.last_schedule_end = None

    def set_mode(self, mode, send, audit):
        if mode not in ("manual", "auto", "schedule"):
            raise ValueError("mode phải là manual, auto hoặc schedule")
        if mode == self.mode:
            return
        previous = self.mode
        self.store.set_mode(mode == "schedule")
        if previous == "schedule" and self.active:
            if self.active["phase"] != "stopping":
                send("STOP", source="schedule")
            self._finish("interrupted", "mode_changed")
        if mode == "schedule":
            if self.cycle_id is not None:
                send("STOP", source="auto")
                self.cycle_id = None
            self.mode = mode
            self.last_condition = None
            audit("auto_mode_changed", previous=previous, mode=mode)
        else:
            super().set_mode(mode, send, audit)

    def manual_stop(self):
        super().manual_stop()
        self.last_schedule_end = self.monotonic()
        if self.active:
            try:
                self._finish("interrupted", "manual_stop_requested")
            except sqlite3.Error:
                # A storage failure must never prevent a manual STOP from reaching the pump.
                logging.exception("Không cập nhật được lịch sử khi yêu cầu dừng bơm")
                self.active = None

    def _guard(self, sample):
        problem = self._problem(sample)
        if problem:
            return problem
        if not sample.get("rain_valid") or sample.get("rain") not in (0, 1):
            return "rain_invalid"
        if sample["rain"] == 1:
            return "rain_detected"
        if sample.get("state") == "FAULT":
            return "fault_locked"
        return None

    def _finish(self, status, reason):
        self.store.mark(self.active["id"], status, reason, finished_at=stamp(self.clock()))
        self.active = None
        self.last_schedule_end = self.monotonic()

    def _request_stop(self, send, reason, outcome):
        status = "running" if self.active["phase"] == "running" else "pending"
        row = send("STOP", source="schedule")
        self.active.update(phase="stopping", stop_cmd_id=row["cmd_id"], reason=reason, outcome=outcome)
        self.store.mark(self.active["id"], status, reason, stop_cmd_id=row["cmd_id"])
        if row["status"] != "pending":
            self._finish("interrupted", reason + ":stop_unconfirmed")

    def _advance(self, sample, send, get_command):
        active = self.active
        if active is None:
            return
        if active["phase"] == "stopping":
            row = get_command(active["stop_cmd_id"])
            if row and row["status"] == "pending":
                return
            state = (row or {}).get("ack", {}).get("state")
            confirmed = row and row["status"] == "confirmed" and state in ("STOPPED", "RESTING", "FAULT")
            if confirmed:
                outcome = "stopped" if state == "FAULT" else active["outcome"]
                self._finish(outcome, "fault_locked" if state == "FAULT" else active["reason"])
            else:
                self._finish("interrupted", active["reason"] + ":stop_unconfirmed")
            return

        problem = self._guard(sample)
        if not problem and sample.get("boot_id") != active["boot_id"]:
            problem = "node_restarted"
        if problem:
            self._request_stop(send, problem, "stopped")
            return
        if active["phase"] == "pending":
            row = get_command(active["cmd_id"])
            if row and row["status"] == "pending":
                return
            if not row or row["status"] == "expired":
                self._request_stop(send, "start_ack_timeout", "failed")
                return
            if row["status"] != "confirmed" or row.get("ack", {}).get("state") != "RUNNING":
                self._finish("failed", row.get("reason") or "start_not_running")
                return
            self.store.mark(active["id"], "running", started_at=stamp(self.clock()))
            active.update(phase="running", deadline=self.monotonic() + active["duration_sec"],
                          start_ack_ms=row.get("ack", {}).get("received_at_ms", int(self.clock().timestamp() * 1000)))
        elif self.monotonic() >= active["deadline"]:
            # The unchanged firmware stops by its own timer. A fresh stopped/resting
            # state also confirms the end without clearing its RESTING interval.
            if sample.get("ts", 0) < active["start_ack_ms"] + active["duration_sec"] * 1000:
                return
            if sample.get("state") in ("STOPPED", "RESTING"):
                self._finish("completed", "duration_elapsed")
            else:
                self._request_stop(send, "duration_elapsed", "completed")

    def _tick_schedule(self, sample, send, get_command, audit):
        self._advance(sample, send, get_command)
        now = self.clock()
        run = self.store.claim_due(now)
        if run is None:
            return
        if (now - datetime.fromisoformat(run["scheduled_at"])).total_seconds() > MAX_LATENESS_SEC:
            reason = "missed_window"
        elif self.mode != "schedule":
            reason = "mode_inactive"
        elif self.active:
            reason = "schedule_busy"
        else:
            reason = self._guard(sample)
            if not reason and sample.get("state") != "STOPPED":
                reason = "pump_not_stopped"
            if not reason and self.last_schedule_end is not None and self.monotonic() - self.last_schedule_end < self.min_gap_sec:
                reason = "min_gap_hold"
        if reason:
            self.store.mark(run["id"], "skipped", reason, finished_at=stamp(now))
            return
        row = send("START", source="schedule", run_limit_sec=run["duration_sec"])
        if row["status"] != "pending":
            self.store.mark(run["id"], "failed", row.get("reason"), cmd_id=row["cmd_id"], finished_at=stamp(now))
            return
        self.active = dict(run, phase="pending", cmd_id=row["cmd_id"], boot_id=sample.get("boot_id"))
        self.store.mark(run["id"], "pending", cmd_id=row["cmd_id"])
        audit("schedule_start", schedule_id=run["schedule_id"], scheduled_at=run["scheduled_at"], cmd_id=row["cmd_id"])

    def tick(self, sample, send, get_command, audit):
        try:
            self._tick_schedule(sample, send, get_command, audit)
        except sqlite3.Error as exc:
            audit("schedule_db_error", reason=str(exc))
        if self.mode != "schedule":
            super().tick(sample, send, get_command, audit)
