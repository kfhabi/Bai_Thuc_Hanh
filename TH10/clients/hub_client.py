"""Thư viện kết nối HTTPS/TLS 1.2 + RBAC dùng chung cho các ứng dụng khách đa nền tảng TH10."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import json
from pathlib import Path
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, Request, build_opener


@dataclass
class ApiResponse:
    status: int
    ok: bool
    data: dict[str, Any]
    latency_ms: float


class GreenhouseHubClient:
    """Client giao tiếp bất đồng bộ/đo độ trễ với máy chủ IntegratedHubService qua HTTPS/RBAC."""

    def __init__(
        self,
        base_url: str = "https://127.0.0.1:8443",
        token: str = "",
        *,
        ca_file: Path | str | None = None,
        client_platform: str = "desktop-tkinter",
        timeout_sec: float = 5.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.ca_file = Path(ca_file) if ca_file else None
        self.client_platform = client_platform
        self.timeout_sec = timeout_sec
        self.latencies_ms: list[float] = []
        self._opener = self._build_opener()

    def _build_opener(self):
        if self.base_url.startswith("https://"):
            if self.ca_file is not None:
                ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(self.ca_file))
            else:
                ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            return build_opener(HTTPSHandler(context=ctx))
        return build_opener()

    def set_credentials(self, *, base_url: str | None = None, token: str | None = None, ca_file: Path | str | None = None):
        if base_url is not None:
            self.base_url = base_url.rstrip("/")
        if token is not None:
            self.token = token.strip()
        if ca_file is not None:
            self.ca_file = Path(ca_file) if str(ca_file).strip() else None
        self._opener = self._build_opener()

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> ApiResponse:
        headers = {
            "Accept": "application/json",
            "X-Client-Platform": self.client_platform,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")

        req = Request(f"{self.base_url}{path}", data=payload, headers=headers, method=method)
        t0 = time.perf_counter()
        try:
            with self._opener.open(req, timeout=self.timeout_sec) as resp:
                raw = resp.read().decode("utf-8")
                dt_ms = (time.perf_counter() - t0) * 1000.0
                self._record_latency(dt_ms)
                parsed = json.loads(raw) if raw else {}
                return ApiResponse(resp.status, 200 <= resp.status < 300, parsed, round(dt_ms, 2))
        except HTTPError as err:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            self._record_latency(dt_ms)
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else {"error": f"http_{err.code}"}
            except ValueError:
                parsed = {"error": f"http_{err.code}", "detail": raw[:200]}
            return ApiResponse(err.code, False, parsed, round(dt_ms, 2))
        except (URLError, TimeoutError, OSError, ssl.SSLError) as exc:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return ApiResponse(0, False, {"error": "network_error", "detail": str(exc)}, round(dt_ms, 2))

    def _record_latency(self, dt_ms: float):
        self.latencies_ms.append(dt_ms)
        if len(self.latencies_ms) > 200:
            self.latencies_ms.pop(0)

    def latency_summary(self) -> dict[str, float | int]:
        if not self.latencies_ms:
            return {"count": 0, "avg_ms": 0.0, "min_ms": 0.0, "max_ms": 0.0, "p95_ms": 0.0}
        ordered = sorted(self.latencies_ms)
        p95_idx = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
        return {
            "count": len(ordered),
            "avg_ms": round(sum(ordered) / len(ordered), 2),
            "min_ms": round(ordered[0], 2),
            "max_ms": round(ordered[-1], 2),
            "p95_ms": round(ordered[p95_idx], 2),
        }

    def whoami(self) -> ApiResponse:
        return self.request("GET", "/api/whoami")

    def get_telemetry(self, device: str = "node01") -> ApiResponse:
        return self.request("GET", f"/api/telemetry?{urlencode({'device': device})}")

    def get_history(self, device: str = "node01", minutes: int = 30) -> ApiResponse:
        return self.request("GET", f"/api/history?{urlencode({'device': device, 'minutes': str(minutes)})}")

    def get_state(self) -> ApiResponse:
        return self.request("GET", "/api/state")

    def list_commands(self) -> ApiResponse:
        return self.request("GET", "/api/commands")

    def get_command(self, cmd_id: str) -> ApiResponse:
        return self.request("GET", f"/api/commands/{cmd_id}")

    def send_command(
        self,
        cmd: str,
        *,
        run_limit_sec: float | None = None,
        duty_pct: int | None = None,
        rest_sec: float | None = None,
    ) -> ApiResponse:
        body: dict[str, Any] = {"cmd": cmd}
        if run_limit_sec is not None:
            body["run_limit_sec"] = run_limit_sec
        if duty_pct is not None:
            body["duty_pct"] = duty_pct
        if rest_sec is not None:
            body["rest_sec"] = rest_sec
        return self.request("POST", "/api/commands", body)

    def wait_for_command(self, cmd_id: str, *, timeout_sec: float = 6.0, poll_interval: float = 0.2) -> ApiResponse:
        deadline = time.monotonic() + timeout_sec
        last = self.get_command(cmd_id)
        while time.monotonic() < deadline:
            if not last.ok or last.data.get("status") != "pending":
                return last
            time.sleep(poll_interval)
            last = self.get_command(cmd_id)
        return last

    def set_mode(self, mode: str) -> ApiResponse:
        return self.request("PUT", "/api/mode", {"mode": mode})

    def set_thresholds(self, start_temp: float, stop_temp: float, run_limit_sec: float | None = None) -> ApiResponse:
        body: dict[str, Any] = {"start_temp": start_temp, "stop_temp": stop_temp}
        if run_limit_sec is not None:
            body["run_limit_sec"] = run_limit_sec
        return self.request("POST", "/api/thresholds", body)

    def get_schedules(self) -> ApiResponse:
        return self.request("GET", "/api/schedules")

    def mutate_schedules(self, action_body: dict[str, Any]) -> ApiResponse:
        return self.request("POST", "/api/schedules", action_body)

    def run_backup(self) -> ApiResponse:
        return self.request("POST", "/api/backup", {})

    def export_history_csv(self, target_path: Path | str, *, device: str = "node01", minutes: int = 30) -> int:
        res = self.get_history(device=device, minutes=minutes)
        if not res.ok:
            raise ValueError(res.data.get("detail") or res.data.get("error") or f"HTTP {res.status}")
        samples = res.data.get("samples") or []
        out = Path(target_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        fields = ["ts", "device_id", "boot_id", "seq", "temp", "temp_valid", "hum", "hum_valid", "rain", "rain_valid"]
        with out.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for row in samples:
                writer.writerow({k: row.get(k, device if k == "device_id" else "") for k in fields})
        return len(samples)
