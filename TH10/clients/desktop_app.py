"""Ứng dụng Desktop Native đa nền tảng (Windows / Linux) cho hệ thống Nhà kính IoT TH10.

Sử dụng Tkinter (thư viện chuẩn Python, không cần cài gói giao diện ngoài) kết hợp luồng nền
bất đồng bộ (Thread + Queue) giao tiếp trực tiếp với máy chủ Hub qua HTTPS TLS 1.2 (ghim ca.crt)
và phân quyền RBAC (Operator / Admin).
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

TH10_DIR = Path(__file__).resolve().parents[1]
if str(TH10_DIR) not in sys.path:
    sys.path.insert(0, str(TH10_DIR))

from clients.hub_client import ApiResponse, GreenhouseHubClient  # noqa: E402

DEFAULT_CA = TH10_DIR / "broker" / "private" / "ca.crt"

MODE_LABELS = {"manual": "Thủ công", "auto": "Tự động", "schedule": "Theo lịch"}
PUMP_LABELS = {
    "RUNNING": ("ĐANG BƠM", "#146c4e"),
    "STOPPED": ("ĐÃ DỪNG", "#34463d"),
    "RESTING": ("ĐANG NGHỈ (FSM)", "#a66508"),
    "FAULT": ("KHÓA AN TOÀN (FAULT)", "#b8233c"),
}
CMD_STATUS_VI = {
    "pending": "Đang chờ ACK (202)",
    "confirmed": "Đã xác nhận (ACK)",
    "rejected": "Bị từ chối",
    "expired": "Quá hạn 5s (Timeout)",
}


class GreenhouseDesktopApp:
    def __init__(
        self,
        root: tk.Tk,
        *,
        base_url: str = "https://127.0.0.1:8443",
        token: str = "",
        ca_file: Path | str | None = DEFAULT_CA if DEFAULT_CA.is_file() else None,
        auto_poll: bool = True,
    ):
        self.root = root
        self.root.title("Trung tâm Nhà kính IoT — Ứng dụng Desktop Native (TH10)")
        self.root.geometry("1180x740")
        self.root.minsize(980, 650)
        self.root.configure(bg="#eef3ef")

        platform_tag = f"desktop-{sys.platform[:12]}"
        if not platform_tag.replace("-", "").isalnum():
            platform_tag = "desktop-tkinter"
        self.client = GreenhouseHubClient(
            base_url=base_url,
            token=token,
            ca_file=ca_file,
            client_platform="desktop-tkinter",
        )

        self.auto_poll = auto_poll
        self.connected = False
        self.role: str | None = None
        self.history_samples: list[dict[str, Any]] = []
        self.latest_telemetry: dict[str, Any] = {}
        self.latest_state: dict[str, Any] = {}
        self.tracked_cmd_id: str | None = None
        self.tracked_cmd_t0: float = 0.0
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._polling_busy = False

        self.url_var = tk.StringVar(value=base_url)
        self.ca_var = tk.StringVar(value=str(ca_file) if ca_file else "")
        self.token_var = tk.StringVar(value=token)
        self.device_var = tk.StringVar(value="node01")
        self.minutes_var = tk.IntVar(value=30)

        self.role_badge_var = tk.StringVar(value="Chưa đăng nhập")
        self.rtt_var = tk.StringVar(value="RTT: — ms")
        self.banner_var = tk.StringVar(value="Nhập địa chỉ Hub HTTPS và Mã truy cập (Bearer Token) để kết nối.")

        self.temp_var = tk.StringVar(value="— °C")
        self.temp_sub_var = tk.StringVar(value="Chờ dữ liệu")
        self.hum_var = tk.StringVar(value="— %")
        self.hum_sub_var = tk.StringVar(value="Chờ dữ liệu")
        self.rain_var = tk.StringVar(value="—")
        self.rain_sub_var = tk.StringVar(value="ADC: —")
        self.pump_var = tk.StringVar(value="—")
        self.pump_sub_var = tk.StringVar(value="Chế độ: —")

        self.limit_var = tk.StringVar(value="30")
        self.duty_var = tk.StringVar(value="75")
        self.rest_var = tk.StringVar(value="6")
        self.ack_status_var = tk.StringVar(value="Trạng thái vòng lệnh: Sẵn sàng.")
        self.start_temp_var = tk.StringVar(value="32.0")
        self.stop_temp_var = tk.StringVar(value="30.0")
        self.sched_time_var = tk.StringVar(value="06:30")
        self.sched_dur_var = tk.StringVar(value="15")
        self.backup_info_var = tk.StringVar(value="Chưa thực hiện sao lưu trong phiên này.")

        self._configure_styles()
        self._build_layout()
        self.root.after(80, self._drain_ui_queue)
        if token:
            self.connect_async()
        if self.auto_poll:
            self.root.after(2000, self._periodic_poll)

    def _configure_styles(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Card.TFrame", background="#ffffff", relief="flat")
        style.configure("App.TFrame", background="#eef3ef")
        style.configure("Primary.TButton", background="#16654a", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=6)
        style.map("Primary.TButton", background=[("active", "#104e39"), ("disabled", "#9ab5aa")])
        style.configure("Danger.TButton", background="#b8233c", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=6)
        style.map("Danger.TButton", background=[("active", "#91192d")])
        style.configure("Action.TButton", font=("Segoe UI", 9, "bold"), padding=5)

    def _build_layout(self):
        # 1. Thanh kết nối & xác thực trên cùng
        top = tk.Frame(self.root, bg="#12261e", padx=14, pady=10)
        top.pack(fill="x")

        title_row = tk.Frame(top, bg="#12261e")
        title_row.pack(fill="x")
        tk.Label(
            title_row,
            text="🌱 Trung tâm Giám sát & Điều khiển Nhà kính — Desktop Native",
            font=("Segoe UI", 13, "bold"),
            bg="#12261e",
            fg="#f3f8f5",
        ).pack(side="left")

        self.rtt_label = tk.Label(title_row, textvariable=self.rtt_var, font=("Consolas", 10, "bold"), bg="#1f3f32", fg="#b8ebd4", padx=8, pady=2)
        self.rtt_label.pack(side="right", padx=(6, 0))
        self.role_label = tk.Label(title_row, textvariable=self.role_badge_var, font=("Segoe UI", 9, "bold"), bg="#334d42", fg="#ffffff", padx=10, pady=2)
        self.role_label.pack(side="right")

        conn_row = tk.Frame(top, bg="#12261e", pady=6)
        conn_row.pack(fill="x")
        tk.Label(conn_row, text="Hub URL:", bg="#12261e", fg="#c6dad0", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(conn_row, textvariable=self.url_var, width=24, font=("Consolas", 9)).pack(side="left", padx=(4, 10))

        tk.Label(conn_row, text="CA Cert:", bg="#12261e", fg="#c6dad0", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(conn_row, textvariable=self.ca_var, width=24, font=("Consolas", 9)).pack(side="left", padx=(4, 4))
        tk.Button(conn_row, text="...", command=self._browse_ca, bg="#254538", fg="#fff", relief="flat", padx=6).pack(side="left", padx=(0, 10))

        tk.Label(conn_row, text="Token:", bg="#12261e", fg="#c6dad0", font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(conn_row, textvariable=self.token_var, show="•", width=22, font=("Consolas", 9)).pack(side="left", padx=(4, 8))

        self.connect_btn = tk.Button(
            conn_row, text="Kết nối", command=self.connect_async,
            bg="#27916c", fg="#ffffff", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=3,
        )
        self.connect_btn.pack(side="left", padx=(0, 10))

        tk.Label(conn_row, text="Trạm:", bg="#12261e", fg="#c6dad0", font=("Segoe UI", 9)).pack(side="left")
        dev_box = ttk.Combobox(conn_row, textvariable=self.device_var, values=("node01", "node02"), state="readonly", width=9)
        dev_box.pack(side="left", padx=(4, 0))
        dev_box.bind("<<ComboboxSelected>>", lambda _e: self.refresh_all_async())

        # 2. Thanh thông báo trạng thái / an toàn
        self.banner_frame = tk.Frame(self.root, bg="#fef4dd", highlightbackground="#e6c883", highlightthickness=1, padx=12, pady=6)
        self.banner_frame.pack(fill="x", padx=14, pady=(8, 4))
        self.banner_label = tk.Label(self.banner_frame, textvariable=self.banner_var, bg="#fef4dd", fg="#7d4b06", font=("Segoe UI", 9, "bold"), anchor="w")
        self.banner_label.pack(fill="x")

        # 3. Lưới 4 chỉ số KPI
        kpi_row = tk.Frame(self.root, bg="#eef3ef")
        kpi_row.pack(fill="x", padx=14, pady=4)
        for idx in range(4):
            kpi_row.columnconfigure(idx, weight=1)

        self._make_kpi_card(kpi_row, 0, "Nhiệt độ môi trường", self.temp_var, self.temp_sub_var, "#c4451f")
        self._make_kpi_card(kpi_row, 1, "Độ ẩm không khí", self.hum_var, self.hum_sub_var, "#0f6780")
        self._make_kpi_card(kpi_row, 2, "Cảm biến mưa (YL-83)", self.rain_var, self.rain_sub_var, "#13221b")
        self.pump_val_lbl = self._make_kpi_card(kpi_row, 3, "Trạng thái Máy bơm & FSM", self.pump_var, self.pump_sub_var, "#146c4e")

        # 4. Khối chính: Trái = Biểu đồ lịch sử; Phải = Bảng điều khiển đa tab
        body = tk.Frame(self.root, bg="#eef3ef")
        body.pack(fill="both", expand=True, padx=14, pady=(4, 12))
        body.columnconfigure(0, weight=5)
        body.columnconfigure(1, weight=6)
        body.rowconfigure(0, weight=1)

        # Khung biểu đồ bên trái
        chart_card = tk.Frame(body, bg="#ffffff", highlightbackground="#d5dfd8", highlightthickness=1, padx=12, pady=10)
        chart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        chart_head = tk.Frame(chart_card, bg="#ffffff")
        chart_head.pack(fill="x", pady=(0, 6))
        tk.Label(chart_head, text="Diễn biến Nhiệt độ & Độ ẩm", font=("Segoe UI", 10, "bold"), bg="#ffffff", fg="#13221b").pack(side="left")
        ttk.Button(chart_head, text="Xuất CSV", style="Action.TButton", command=self._export_csv_dialog).pack(side="right")
        for mins in (60, 30, 15):
            rb = tk.Radiobutton(
                chart_head, text=f"{mins}p", variable=self.minutes_var, value=mins,
                command=self.refresh_history_async, bg="#ffffff", font=("Segoe UI", 9),
            )
            rb.pack(side="right", padx=2)

        self.chart_canvas = tk.Canvas(chart_card, bg="#f9fbf9", highlightthickness=1, highlightbackground="#dfe6e1", height=280)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Configure>", lambda _e: self._draw_chart())
        tk.Label(
            chart_card,
            text="Đỏ: Nhiệt độ (°C) · Xanh: Độ ẩm (%RH) — Tự động ngắt nét khi mẫu lỗi (null) hoặc gián đoạn > 15s.",
            font=("Segoe UI", 8), bg="#ffffff", fg="#64766d", anchor="w",
        ).pack(fill="x", pady=(6, 0))

        # Khung Tab chức năng bên phải
        notebook = ttk.Notebook(body)
        notebook.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self._build_control_tab(notebook)
        self._build_automation_tab(notebook)
        self._build_journal_tab(notebook)

    def _make_kpi_card(self, parent: tk.Frame, col: int, title: str, val_var: tk.StringVar, sub_var: tk.StringVar, color: str) -> tk.Label:
        card = tk.Frame(parent, bg="#ffffff", highlightbackground="#d5dfd8", highlightthickness=1, padx=12, pady=8)
        card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 5, 0))
        tk.Label(card, text=title, font=("Segoe UI", 9, "bold"), bg="#ffffff", fg="#5c6e65", anchor="w").pack(fill="x")
        val_lbl = tk.Label(card, textvariable=val_var, font=("Segoe UI", 17, "bold"), bg="#ffffff", fg=color, anchor="w")
        val_lbl.pack(fill="x", pady=(2, 2))
        tk.Label(card, textvariable=sub_var, font=("Segoe UI", 8), bg="#ffffff", fg="#5c6e65", anchor="w").pack(fill="x")
        return val_lbl

    def _build_control_tab(self, notebook: ttk.Notebook):
        tab = tk.Frame(notebook, bg="#ffffff", padx=12, pady=12)
        notebook.add(tab, text=" Điều khiển & ACK ")

        tk.Label(tab, text="Điều khiển Máy bơm (Vòng lệnh bất đồng bộ cmd_id ↔ ACK)", font=("Segoe UI", 10, "bold"), bg="#ffffff").pack(anchor="w")
        btn_row = tk.Frame(tab, bg="#ffffff", pady=8)
        btn_row.pack(fill="x")
        self.btn_start = ttk.Button(btn_row, text="BẬT MÁY BƠM (START)", style="Primary.TButton", command=lambda: self.send_command_async("START"))
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_stop = ttk.Button(btn_row, text="DỪNG KHẨN CẤP (STOP)", style="Danger.TButton", command=lambda: self.send_command_async("STOP"))
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_reset = ttk.Button(btn_row, text="MỞ KHÓA LỖI (RESET)", style="Action.TButton", command=lambda: self.send_command_async("RESET"))
        self.btn_reset.pack(side="left")

        ack_frame = tk.Frame(tab, bg="#f4f7f5", highlightbackground="#bdd6ca", highlightthickness=1, padx=10, pady=8)
        ack_frame.pack(fill="x", pady=(2, 10))
        tk.Label(ack_frame, textvariable=self.ack_status_var, font=("Consolas", 9), bg="#f4f7f5", fg="#13221b", justify="left", wraplength=500, anchor="w").pack(fill="x")

        param_row = tk.Frame(tab, bg="#ffffff")
        param_row.pack(fill="x", pady=4)
        tk.Label(param_row, text="Hạn chạy (3–300s):", bg="#ffffff", font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
        tk.Entry(param_row, textvariable=self.limit_var, width=7).grid(row=0, column=1, padx=4)
        ttk.Button(param_row, text="Đặt hạn", style="Action.TButton", command=self._apply_limit).grid(row=0, column=2, padx=(0, 10))

        tk.Label(param_row, text="PWM (%):", bg="#ffffff", font=("Segoe UI", 9)).grid(row=0, column=3, sticky="w")
        tk.Entry(param_row, textvariable=self.duty_var, width=6).grid(row=0, column=4, padx=4)
        ttk.Button(param_row, text="Đặt PWM", style="Action.TButton", command=self._apply_duty).grid(row=0, column=5, padx=(0, 10))

        tk.Label(param_row, text="Nghỉ (s):", bg="#ffffff", font=("Segoe UI", 9)).grid(row=0, column=6, sticky="w")
        tk.Entry(param_row, textvariable=self.rest_var, width=6).grid(row=0, column=7, padx=4)
        ttk.Button(param_row, text="Đặt nghỉ", style="Action.TButton", command=self._apply_rest).grid(row=0, column=8)

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=12)
        tk.Label(tab, text="Ngoại vi tại nhà kính (Đèn LED & Còi báo hiệu)", font=("Segoe UI", 10, "bold"), bg="#ffffff").pack(anchor="w")

        periph_row = tk.Frame(tab, bg="#ffffff", pady=8)
        periph_row.pack(fill="x")
        for label, cmd in (("Đèn: Bật", "STRIP_ON"), ("Đèn: Nháy", "STRIP_BLINK"), ("Đèn: Tắt", "STRIP_OFF"),
                           ("Còi: Bíp", "BUZZER"), ("Còi: Nhạc", "MELODY"), ("Còi: Tắt", "BUZZER_OFF")):
            ttk.Button(periph_row, text=label, style="Action.TButton", command=lambda c=cmd: self.send_command_async(c)).pack(side="left", padx=(0, 5))

    def _build_automation_tab(self, notebook: ttk.Notebook):
        tab = tk.Frame(notebook, bg="#ffffff", padx=12, pady=12)
        notebook.add(tab, text=" Tự động, Lịch & Sao lưu ")

        tk.Label(tab, text="Chế độ vận hành & Luật Dải trễ Hysteresis (Quyền Admin)", font=("Segoe UI", 10, "bold"), bg="#ffffff").pack(anchor="w")
        mode_row = tk.Frame(tab, bg="#ffffff", pady=6)
        mode_row.pack(fill="x")
        for m_key, m_lbl in (("manual", "Thủ công"), ("auto", "Tự động (Nhiệt độ)"), ("schedule", "Theo lịch hằng ngày")):
            ttk.Button(mode_row, text=m_lbl, style="Action.TButton", command=lambda m=m_key: self.set_mode_async(m)).pack(side="left", padx=(0, 6))

        th_row = tk.Frame(tab, bg="#ffffff", pady=4)
        th_row.pack(fill="x")
        tk.Label(th_row, text="Ngưỡng bật (°C):", bg="#ffffff").pack(side="left")
        tk.Entry(th_row, textvariable=self.start_temp_var, width=7).pack(side="left", padx=(4, 12))
        tk.Label(th_row, text="Ngưỡng tắt (°C):", bg="#ffffff").pack(side="left")
        tk.Entry(th_row, textvariable=self.stop_temp_var, width=7).pack(side="left", padx=(4, 12))
        ttk.Button(th_row, text="Lưu ngưỡng", style="Primary.TButton", command=self.save_thresholds_async).pack(side="left")

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=10)
        tk.Label(tab, text="Lịch tưới hằng ngày (UTC+7 · lưu bền SQLite)", font=("Segoe UI", 10, "bold"), bg="#ffffff").pack(anchor="w")

        sc_add = tk.Frame(tab, bg="#ffffff", pady=4)
        sc_add.pack(fill="x")
        tk.Label(sc_add, text="Giờ (HH:MM):", bg="#ffffff").pack(side="left")
        tk.Entry(sc_add, textvariable=self.sched_time_var, width=8).pack(side="left", padx=(4, 10))
        tk.Label(sc_add, text="Thời lượng (3–300s):", bg="#ffffff").pack(side="left")
        tk.Entry(sc_add, textvariable=self.sched_dur_var, width=7).pack(side="left", padx=(4, 10))
        ttk.Button(sc_add, text="Thêm lịch", style="Action.TButton", command=self.add_schedule_async).pack(side="left", padx=(0, 6))
        ttk.Button(sc_add, text="Xóa lịch chọn", style="Action.TButton", command=self.delete_selected_schedule_async).pack(side="left")

        self.sched_tree = ttk.Treeview(tab, columns=("id", "time", "dur", "state", "next"), show="headings", height=4)
        for col, text, w in (("id", "ID", 42), ("time", "Giờ", 70), ("dur", "Thời lượng", 85), ("state", "Trạng thái", 85), ("next", "Lượt kế tiếp", 180)):
            self.sched_tree.heading(col, text=text)
            self.sched_tree.column(col, width=w, anchor="center")
        self.sched_tree.pack(fill="x", pady=4)

        ttk.Separator(tab, orient="horizontal").pack(fill="x", pady=10)
        bk_row = tk.Frame(tab, bg="#ffffff")
        bk_row.pack(fill="x")
        ttk.Button(bk_row, text="Sao lưu SQLite Trực tuyến (SHA-256)", style="Primary.TButton", command=self.run_backup_async).pack(side="left")
        tk.Label(tab, textvariable=self.backup_info_var, font=("Consolas", 8), bg="#ffffff", fg="#34463d", wraplength=510, justify="left").pack(anchor="w", pady=(6, 0))

    def _build_journal_tab(self, notebook: ttk.Notebook):
        tab = tk.Frame(notebook, bg="#ffffff", padx=12, pady=12)
        notebook.add(tab, text=" Nhật ký Đồng bộ Đa nền tảng ")

        tk.Label(
            tab,
            text="Danh sách lệnh thời gian thực từ Máy chủ (/api/commands) — đồng bộ giữa Desktop, Web & Mobile PWA",
            font=("Segoe UI", 9, "bold"), bg="#ffffff",
        ).pack(anchor="w", pady=(0, 6))

        self.cmd_tree = ttk.Treeview(tab, columns=("time", "cmd", "source", "status", "reason", "id"), show="headings", height=11)
        for col, text, w in (
            ("time", "Thời gian", 80),
            ("cmd", "Lệnh", 88),
            ("source", "Nguồn", 72),
            ("status", "Trạng thái", 125),
            ("reason", "Lý do / Phản hồi", 115),
            ("id", "cmd_id", 105),
        ):
            self.cmd_tree.heading(col, text=text)
            self.cmd_tree.column(col, width=w, anchor="center")
        self.cmd_tree.pack(fill="both", expand=True)

    def _browse_ca(self):
        chosen = filedialog.askopenfilename(title="Chọn chứng chỉ CA (ca.crt)", filetypes=[("CA Certificate", "*.crt *.pem"), ("All files", "*.*")])
        if chosen:
            self.ca_var.set(chosen)

    def _post_ui(self, fn: Callable[[], None]):
        self._ui_queue.put(fn)

    def _drain_ui_queue(self):
        try:
            while True:
                fn = self._ui_queue.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.root.after(80, self._drain_ui_queue)

    def _set_banner(self, text: str, tone: str = "warn"):
        palette = {
            "ok": ("#e6f6ee", "#addbc5", "#10523b"),
            "warn": ("#fef4dd", "#e6c883", "#7d4b06"),
            "bad": ("#fde9ed", "#edb4c0", "#961a30"),
        }
        bg, border, fg = palette.get(tone, palette["warn"])
        self.banner_var.set(text)
        self.banner_frame.configure(bg=bg, highlightbackground=border)
        self.banner_label.configure(bg=bg, fg=fg)

    def connect_async(self):
        url = self.url_var.get().strip()
        ca = self.ca_var.get().strip()
        tok = self.token_var.get().strip()
        ca_path = Path(ca) if ca else None
        self.client.set_credentials(base_url=url, token=tok, ca_file=ca_path)
        self._set_banner("Đang xác thực TLS & quyền truy cập với máy chủ Hub…", "warn")

        def worker():
            who = self.client.whoami()
            if who.status == 200:
                self._post_ui(lambda: self._on_connected(who))
                self._fetch_all_worker()
            elif who.status == 401:
                self._post_ui(lambda: self._on_auth_failed("Mã truy cập (Bearer Token) không hợp lệ (HTTP 401)."))
            else:
                detail = who.data.get("detail") or who.data.get("error") or f"HTTP {who.status}"
                self._post_ui(lambda: self._on_auth_failed(f"Không kết nối được Hub: {detail}"))

        threading.Thread(target=worker, daemon=True).start()

    def _on_connected(self, who: ApiResponse):
        self.connected = True
        self.role = who.data.get("role")
        r_lbl = "QUẢN TRỊ (ADMIN)" if self.role == "admin" else "VẬN HÀNH (OPERATOR)"
        self.role_badge_var.set(r_lbl)
        self.role_label.configure(bg="#146c4e" if self.role == "admin" else "#a66508")
        self.rtt_var.set(f"RTT: {who.latency_ms:.0f} ms")
        self._set_banner(f"Đã kết nối bảo mật tới {self.client.base_url} với quyền {r_lbl}.", "ok")

    def _on_auth_failed(self, msg: str):
        self.connected = False
        self.role = None
        self.role_badge_var.set("Chưa xác thực")
        self.role_label.configure(bg="#961a30")
        self._set_banner(msg, "bad")

    def _periodic_poll(self):
        if self.connected and not self._polling_busy:
            self.refresh_all_async()
        if self.auto_poll:
            self.root.after(2000, self._periodic_poll)

    def refresh_all_async(self):
        if not self.connected:
            return
        self._polling_busy = True
        threading.Thread(target=self._fetch_all_worker, daemon=True).start()

    def refresh_history_async(self):
        if not self.connected:
            return

        def worker():
            dev = self.device_var.get()
            mins = self.minutes_var.get()
            h_res = self.client.get_history(dev, mins)
            if h_res.ok:
                self._post_ui(lambda: self._apply_history(h_res.data))

        threading.Thread(target=worker, daemon=True).start()

    def _fetch_all_worker(self):
        try:
            dev = self.device_var.get()
            mins = self.minutes_var.get()
            t_res = self.client.get_telemetry(dev)
            s_res = self.client.get_state()
            c_res = self.client.list_commands()
            h_res = self.client.get_history(dev, mins)
            sc_res = self.client.get_schedules()
            self._post_ui(lambda: self._apply_snapshot(t_res, s_res, c_res, h_res, sc_res))
        finally:
            self._polling_busy = False

    def _apply_snapshot(
        self,
        t_res: ApiResponse,
        s_res: ApiResponse,
        c_res: ApiResponse,
        h_res: ApiResponse,
        sc_res: ApiResponse,
    ):
        if t_res.status == 401 or s_res.status == 401:
            self._on_auth_failed("Phiên làm việc hết hiệu lực (HTTP 401).")
            return
        if t_res.status == 0 or s_res.status == 0:
            self._set_banner("MẤT KẾT NỐI MÁY CHỦ HUB — Chế độ an toàn: ngừng cập nhật số đo trực tiếp!", "bad")
            return

        stats = self.client.latency_summary()
        self.rtt_var.set(f"RTT: {t_res.latency_ms:.0f} ms (TB {stats['avg_ms']:.0f} ms)")

        if s_res.ok:
            st = s_res.data
            self.latest_state = st
            self.btn_start.configure(state="normal" if st.get("manual_start_allowed", True) else "disabled")

        if t_res.ok:
            t = t_res.data
            self.latest_telemetry = t
            avail = t.get("availability")
            age_s = round((t.get("age_ms") or 0) / 1000)
            if avail == "fresh":
                self._set_banner(
                    f"Trực tiếp trạm {t.get('device_id')} (seq #{t.get('seq')}, tuổi mẫu {age_s}s) · "
                    f"MQTT: {'Sẵn sàng' if self.latest_state.get('broker_ready') else 'Mất kết nối'}",
                    "ok" if self.latest_state.get("broker_ready") else "warn",
                )
            elif avail == "stale":
                self._set_banner(f"CẢNH BÁO DỮ LIỆU ĐÃ CŨ: Trạm {t.get('device_id')} ngừng cập nhật {age_s}s (> 30s)!", "warn")
            else:
                self._set_banner(f"Trạm {t.get('device_id')} chưa có dữ liệu trong SQLite.", "warn")

            if t.get("temp_valid") and isinstance(t.get("temp"), (int, float)):
                self.temp_var.set(f"{t['temp']:.1f} °C")
                self.temp_sub_var.set(f"Hợp lệ · seq #{t.get('seq')}")
            else:
                self.temp_var.set("LỖI ĐO")
                self.temp_sub_var.set(f"Cờ valid=false ({t.get('quality_reason') or 'null'})")

            if t.get("hum_valid") and isinstance(t.get("hum"), (int, float)):
                self.hum_var.set(f"{t['hum']:.1f} %")
                self.hum_sub_var.set(f"Phiên {t.get('boot_id') or '—'}")
            else:
                self.hum_var.set("LỖI ĐO")
                self.hum_sub_var.set("Mẫu độ ẩm không hợp lệ")

            if t.get("rain_valid"):
                self.rain_var.set("CÓ MƯA" if t.get("rain") else "KHÔ RÁO")
                self.rain_sub_var.set(f"ADC: {t.get('rain_adc', '—')}")
            else:
                self.rain_var.set("Chưa rõ")
                self.rain_sub_var.set("Không có cờ rain_valid")

            p_raw = t.get("state") or "—"
            p_lbl, p_col = PUMP_LABELS.get(p_raw, (p_raw, "#13221b"))
            self.pump_var.set(p_lbl)
            self.pump_val_lbl.configure(fg=p_col)
            m_name = MODE_LABELS.get(self.latest_state.get("mode", ""), self.latest_state.get("mode", "—"))
            self.pump_sub_var.set(f"Chế độ: {m_name}")

        if c_res.ok:
            self._apply_commands(c_res.data.get("commands") or [])
        if h_res.ok:
            self._apply_history(h_res.data)
        if sc_res.ok:
            self._apply_schedules(sc_res.data.get("schedules") or [])

    def _apply_history(self, h_data: dict[str, Any]):
        self.history_samples = h_data.get("samples") or []
        self._draw_chart()

    def _apply_commands(self, cmds: list[dict[str, Any]]):
        self.cmd_tree.delete(*self.cmd_tree.get_children())
        for c in cmds[:20]:
            ts = c.get("issued_at_ms")
            t_str = datetime.fromtimestamp(ts / 1000).strftime("%H:%M:%S") if isinstance(ts, (int, float)) else "—"
            st_vi = CMD_STATUS_VI.get(c.get("status", ""), c.get("status", ""))
            self.cmd_tree.insert("", "end", values=(
                t_str, c.get("cmd"), c.get("source"), st_vi, c.get("reason") or "ok", str(c.get("cmd_id", ""))[:12],
            ))

        if self.tracked_cmd_id:
            found = next((c for c in cmds if c.get("cmd_id") == self.tracked_cmd_id), None)
            if found and found.get("status") != "pending":
                ack = found.get("ack") or {}
                if ack.get("received_at_ms") and found.get("issued_at_ms"):
                    ack_ms = ack["received_at_ms"] - found["issued_at_ms"]
                else:
                    ack_ms = round((time.perf_counter() - self.tracked_cmd_t0) * 1000)
                st_vi = CMD_STATUS_VI.get(found["status"], found["status"])
                extra = f" · Độ trễ lệnh–ACK: {ack_ms} ms" if found["status"] == "confirmed" else ""
                self.ack_status_var.set(
                    f"Kết quả lệnh {found['cmd']}: {st_vi}{extra}\n"
                    f"cmd_id: {found['cmd_id']} · lý do: {found.get('reason') or 'ok'}"
                )
                self.tracked_cmd_id = None

    def _apply_schedules(self, schedules: list[dict[str, Any]]):
        selected = self.sched_tree.selection()
        sel_id = self.sched_tree.item(selected[0], "values")[0] if selected else None
        self.sched_tree.delete(*self.sched_tree.get_children())
        for s in schedules:
            iid = self.sched_tree.insert("", "end", values=(
                s.get("id"), s.get("time"), f"{s.get('duration_sec')} giây",
                "Đang bật" if s.get("enabled") else "Tạm tắt", s.get("next_due"),
            ))
            if sel_id is not None and str(s.get("id")) == str(sel_id):
                self.sched_tree.selection_set(iid)

    def _draw_chart(self):
        c = self.chart_canvas
        c.delete("all")
        w = max(200, c.winfo_width())
        h = max(160, c.winfo_height())
        pad_l, pad_r, pad_t, pad_b = 34, 14, 14, 22
        pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

        for i in range(5):
            y = pad_t + (ph * i) / 4
            c.create_line(pad_l, y, w - pad_r, y, fill="#e3ebe5")
            t_label = 45 - i * (35 / 4)
            c.create_text(pad_l - 6, y, text=f"{t_label:.0f}°", anchor="e", fill="#8a503e", font=("Segoe UI", 8))

        if len(self.history_samples) < 2:
            c.create_text(w / 2, h / 2, text="Chưa đủ mẫu lịch sử để vẽ đồ thị", fill="#687a71", font=("Segoe UI", 10))
            return

        t_min = self.history_samples[0]["ts"]
        t_max = max(t_min + 1000, self.history_samples[-1]["ts"])
        max_gap_ms = 15_000

        def draw_series(field: str, lo: float, hi: float, color: str):
            segment: list[float] = []
            prev_ts = 0
            for s in self.history_samples:
                valid = bool(s.get(f"{field}_valid")) and isinstance(s.get(field), (int, float))
                if not valid or (segment and s["ts"] - prev_ts > max_gap_ms):
                    if len(segment) >= 4:
                        c.create_line(*segment, fill=color, width=2, smooth=False)
                    segment = []
                if not valid:
                    continue
                x = pad_l + ((s["ts"] - t_min) / (t_max - t_min)) * pw
                norm = min(1.0, max(0.0, (float(s[field]) - lo) / (hi - lo)))
                y = pad_t + (1.0 - norm) * ph
                segment.extend((x, y))
                prev_ts = s["ts"]
            if len(segment) >= 4:
                c.create_line(*segment, fill=color, width=2, smooth=False)

        draw_series("temp", 10.0, 45.0, "#c4451f")
        draw_series("hum", 0.0, 100.0, "#0f6780")

    def send_command_async(self, cmd: str, **params):
        if not self.connected:
            self._set_banner("Vui lòng kết nối tới Hub trước khi gửi lệnh điều khiển.", "warn")
            return
        self.tracked_cmd_t0 = time.perf_counter()
        self.ack_status_var.set(f"Đang gửi lệnh {cmd} tới Hub…")

        def worker():
            res = self.client.send_command(cmd, **params)
            def update():
                if res.status == 202:
                    cid = res.data.get("cmd_id")
                    self.tracked_cmd_id = cid
                    self.ack_status_var.set(f"HTTP 202 Pending: Đang chờ ESP32 phản hồi ACK (tối đa 5s)…\ncmd_id: {cid}")
                elif res.status == 409:
                    self.tracked_cmd_id = None
                    self.ack_status_var.set(f"Lệnh {cmd} bị từ chối (HTTP 409): {res.data.get('reason')}\ncmd_id: {res.data.get('cmd_id', '—')}")
                else:
                    self.tracked_cmd_id = None
                    self.ack_status_var.set(f"Lỗi gửi lệnh (HTTP {res.status}): {res.data.get('detail') or res.data.get('error')}")
            self._post_ui(update)
            self._fetch_all_worker()

        threading.Thread(target=worker, daemon=True).start()

    def _apply_limit(self):
        try:
            self.send_command_async("SET_LIMIT", run_limit_sec=float(self.limit_var.get()))
        except ValueError:
            self.ack_status_var.set("Hạn chạy phải là số hợp lệ (3–300 giây).")

    def _apply_duty(self):
        try:
            self.send_command_async("SET_DUTY", duty_pct=int(self.duty_var.get()))
        except ValueError:
            self.ack_status_var.set("Công suất PWM phải là số nguyên (10–100%).")

    def _apply_rest(self):
        try:
            self.send_command_async("SET_REST", rest_sec=float(self.rest_var.get()))
        except ValueError:
            self.ack_status_var.set("Thời gian nghỉ phải là số hợp lệ (0–300 giây).")

    def set_mode_async(self, mode: str):
        def worker():
            res = self.client.set_mode(mode)
            if res.status == 403:
                self._post_ui(lambda: self._set_banner("Bị chặn HTTP 403: Tài khoản Operator không có quyền đổi chế độ vận hành!", "bad"))
            elif res.ok:
                self._post_ui(lambda: self._set_banner(f"Đã chuyển chế độ vận hành sang {MODE_LABELS.get(mode, mode)}.", "ok"))
            self._fetch_all_worker()
        threading.Thread(target=worker, daemon=True).start()

    def save_thresholds_async(self):
        try:
            st_val = float(self.start_temp_var.get())
            sp_val = float(self.stop_temp_var.get())
        except ValueError:
            self._set_banner("Ngưỡng nhiệt độ phải là số thực hợp lệ.", "warn")
            return

        def worker():
            res = self.client.set_thresholds(st_val, sp_val)
            if res.status == 403:
                self._post_ui(lambda: self._set_banner("Bị chặn HTTP 403: Chỉ Admin mới được đổi ngưỡng nhiệt độ!", "bad"))
            elif res.ok:
                self._post_ui(lambda: self._set_banner(f"Đã cập nhật ngưỡng Hysteresis: Bật ≥ {st_val}°C, Tắt ≤ {sp_val}°C.", "ok"))
            else:
                self._post_ui(lambda: self._set_banner(res.data.get("detail") or "Lỗi cập nhật ngưỡng.", "warn"))
            self._fetch_all_worker()
        threading.Thread(target=worker, daemon=True).start()

    def add_schedule_async(self):
        hhmm = self.sched_time_var.get().strip()
        try:
            dur = int(self.sched_dur_var.get())
        except ValueError:
            self._set_banner("Thời lượng tưới phải là số nguyên 3–300 giây.", "warn")
            return

        def worker():
            res = self.client.mutate_schedules({"action": "add", "time": hhmm, "duration_sec": dur})
            if res.status == 403:
                self._post_ui(lambda: self._set_banner("Bị chặn HTTP 403: Chỉ Admin mới được thêm lịch tưới!", "bad"))
            elif not res.ok:
                self._post_ui(lambda: self._set_banner(res.data.get("detail") or "Không thêm được lịch tưới.", "warn"))
            self._fetch_all_worker()
        threading.Thread(target=worker, daemon=True).start()

    def delete_selected_schedule_async(self):
        sel = self.sched_tree.selection()
        if not sel:
            return
        sid = int(self.sched_tree.item(sel[0], "values")[0])

        def worker():
            res = self.client.mutate_schedules({"action": "remove", "id": sid})
            if res.status == 403:
                self._post_ui(lambda: self._set_banner("Bị chặn HTTP 403: Chỉ Admin mới được xóa lịch tưới!", "bad"))
            self._fetch_all_worker()
        threading.Thread(target=worker, daemon=True).start()

    def run_backup_async(self):
        def worker():
            res = self.client.run_backup()
            if res.status == 403:
                self._post_ui(lambda: self.backup_info_var.set("HTTP 403 Forbidden: Tài khoản Operator không có quyền sao lưu."))
            elif res.ok:
                d = res.data
                self._post_ui(lambda: self.backup_info_var.set(
                    f"Tệp: {d.get('file')} ({d.get('rows')} dòng, integrity={d.get('integrity')})\nSHA-256: {d.get('sha256')}"
                ))
        threading.Thread(target=worker, daemon=True).start()

    def _export_csv_dialog(self):
        if not self.connected:
            return
        target = filedialog.asksaveasfilename(
            title="Lưu lịch sử số đo ra CSV",
            defaultextension=".csv",
            initialfile=f"telemetry_{self.device_var.get()}_{self.minutes_var.get()}m_desktop.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not target:
            return
        try:
            count = self.client.export_history_csv(target, device=self.device_var.get(), minutes=self.minutes_var.get())
            messagebox.showinfo("Xuất CSV thành công", f"Đã xuất {count} bản ghi ra tệp:\n{target}")
        except ValueError as exc:
            messagebox.showerror("Lỗi xuất CSV", str(exc))


def run_smoke_test(base_url: str, token: str, ca_file: Path | None, csv_out: Path | None = None) -> dict[str, Any]:
    """Khởi tạo giao diện Tkinter thật, kiểm tra luồng đọc số đo + vẽ biểu đồ + xuất CSV rồi đóng sạch."""
    root = tk.Tk()
    root.withdraw()
    try:
        app = GreenhouseDesktopApp(root, base_url=base_url, token=token, ca_file=ca_file, auto_poll=False)
        who = app.client.whoami()
        if not who.ok:
            raise RuntimeError(f"whoami failed: {who.status} {who.data}")
        app._on_connected(who)
        t_res = app.client.get_telemetry("node01")
        s_res = app.client.get_state()
        c_res = app.client.list_commands()
        h_res = app.client.get_history("node01", 30)
        sc_res = app.client.get_schedules()
        app._apply_snapshot(t_res, s_res, c_res, h_res, sc_res)
        root.update_idletasks()

        exported = 0
        if csv_out is not None:
            exported = app.client.export_history_csv(csv_out, device="node01", minutes=30)

        return {
            "gui_initialized": True,
            "role_badge": app.role_badge_var.get(),
            "temp_display": app.temp_var.get(),
            "hum_display": app.hum_var.get(),
            "pump_display": app.pump_var.get(),
            "chart_items_drawn": len(app.chart_canvas.find_all()),
            "command_rows": len(app.cmd_tree.get_children()),
            "csv_rows_exported": exported,
            "latency": app.client.latency_summary(),
        }
    finally:
        root.destroy()


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.environ.get("TH10_HUB_URL", "https://127.0.0.1:8443"))
    parser.add_argument("--token", default=os.environ.get("TH10_TOKEN", ""))
    parser.add_argument("--ca", type=Path, default=DEFAULT_CA if DEFAULT_CA.is_file() else None)
    parser.add_argument("--smoke-test", action="store_true", help="Chạy tự kiểm giao diện Tkinter rồi thoát")
    parser.add_argument("--csv-out", type=Path, help="Đường dẫn xuất CSV khi chạy --smoke-test")
    args = parser.parse_args(argv)

    if args.smoke_test:
        report = run_smoke_test(args.url, args.token, args.ca, args.csv_out)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    root = tk.Tk()
    GreenhouseDesktopApp(root, base_url=args.url, token=args.token, ca_file=args.ca)
    root.mainloop()


if __name__ == "__main__":
    main()
