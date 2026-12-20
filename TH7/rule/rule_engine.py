"""Luật tự động Hysteresis nhiệt độ chạy trên PC (TH07); node ESP32 giữ khóa an toàn cuối cùng."""

import math
import time


class RuleEngine:
    start_temp = 32.0
    stop_temp = 30.0
    max_age_ms = 7000
    run_limit_sec = 5.0
    min_gap_sec = 6.0

    def __init__(self):
        self.mode = "manual"
        self.armed = True
        self.cycle_id = None
        self.cycle_deadline = 0.0
        self.last_cmd_at = 0.0
        self.last_condition = None

    def set_mode(self, mode: str, send, audit):
        if mode not in ("manual", "auto"):
            raise ValueError("mode phải là manual hoặc auto")
        if mode == self.mode:
            return
        prev = self.mode
        self.mode = mode
        self.last_condition = None
        audit("auto_mode_changed", previous=prev, mode=mode)
        # Khi chuyển từ tự động về thủ công trong lúc chu kỳ tự động còn hiệu lực -> chủ động gửi STOP.
        if mode == "manual" and self.cycle_id is not None:
            stop = send("STOP", source="auto")
            audit("auto_handoff_stop", cmd_id=stop["cmd_id"], status=stop["status"])
            self.cycle_id = None

    def allows_manual_start(self) -> bool:
        return self.mode == "manual"

    def manual_start_sent(self):
        self.last_cmd_at = time.monotonic()

    def manual_stop(self):
        self.armed = False
        self.cycle_id = None

    def _problem(self, sample: dict | None) -> str | None:
        if not sample or sample.get("availability") != "fresh":
            return (sample or {}).get("availability", "empty")
        if sample.get("age_ms", 999999) > self.max_age_ms:
            return "stale"
        t, h = sample.get("temp"), sample.get("hum")
        if not sample.get("temp_valid") or not sample.get("hum_valid"):
            return "invalid_reading"
        if type(t) not in (int, float) or not math.isfinite(t) or not (-40 <= t <= 100):
            return "invalid_temperature"
        if type(h) not in (int, float) or not math.isfinite(h) or not (0 <= h <= 100):
            return "invalid_humidity"
        return None

    def _log_cond(self, cond: str, sample: dict | None, audit):
        if cond == self.last_condition:
            return
        self.last_condition = cond
        s = sample or {}
        audit("auto_condition", condition=cond, temp=s.get("temp"), hum=s.get("hum"),
              sample_age_ms=s.get("age_ms"), seq=s.get("seq"), state=s.get("state"),
              armed=self.armed, start_temp_c=self.start_temp, stop_temp_c=self.stop_temp)

    def tick(self, sample: dict | None, send, get_command, audit):
        now = time.monotonic()
        prob = self._problem(sample)
        is_raining = bool(sample and sample.get("rain_valid") and sample.get("rain") == 1)
        cooled = (prob is None and sample["temp"] <= self.stop_temp)
        if cooled:
            self.armed = True
        if self.mode != "auto":
            return

        if self.cycle_id:
            start_cmd = get_command(self.cycle_id)
            if start_cmd and start_cmd["status"] == "rejected":
                self._log_cond(start_cmd["reason"] or "start_rejected", sample, audit)
                self.cycle_id = None
                return
            stop_why = prob or ("rain_detected" if is_raining else ("below_stop_threshold" if cooled else ("run_time_limit" if now >= self.cycle_deadline else None)))
            if stop_why:
                stop = send("STOP", source="auto")
                audit("auto_stop", reason=stop_why, temp=(sample or {}).get("temp"),
                      rain=(sample or {}).get("rain"), cmd_id=stop["cmd_id"], start_id=self.cycle_id)
                self.cycle_id = None
                self.last_cmd_at = now
            return

        if prob:
            cond = prob
        elif sample.get("state") == "FAULT":
            cond = "fault_locked"
        elif sample.get("state") not in (None, "STOPPED"):
            cond = "not_stopped"
        elif is_raining:
            cond = "rain_detected"
        elif not self.armed:
            cond = "waiting_for_hysteresis"
        elif sample["temp"] < self.start_temp:
            cond = "below_start_threshold"
        elif self.last_cmd_at and (now - self.last_cmd_at < self.min_gap_sec):
            cond = "min_gap_hold"
        else:
            cmd = send("START", source="auto")
            cond = cmd["reason"] or "start_requested"
            audit("auto_start", temp=sample["temp"], hum=sample["hum"],
                  sample_age_ms=sample["age_ms"], seq=sample.get("seq"),
                  cmd_id=cmd["cmd_id"], status=cmd["status"])
            self.armed = False
            self.last_cmd_at = now
            if cmd["status"] == "pending":
                self.cycle_id = cmd["cmd_id"]
                self.cycle_deadline = now + self.run_limit_sec
        self._log_cond(cond, sample, audit)
