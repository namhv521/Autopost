"""Giao diện Desktop Tkinter cho Autopost TikTok trên MuMuPlayer 12 + Local Proxy Relay (ADB reverse) + TikTok Studio APK."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from autopost.accounts_reader import (
    AUTOREGTIK_DEFAULT_EXCEL,
    AutopostTracker,
    DEFAULT_CLONED_EXCEL_REL,
    clone_excel_from_autoregtik,
    parse_accounts_text,
    read_accounts_from_excel,
)
from autopost.browser.mumu_engine import (
    DEFAULT_AUTOREGTIK_XAPK,
    MuMuController,
    MuMuEngineError,
    find_mumu_manager,
)
from autopost.browser.proxy_relay import parse_proxies_text
from autopost.ui.theme import ACCENT, BORDER, FIELD, MUTED, SELECTED, TEXT, apply_theme
from scripts.context import (
    DEFAULT_DELAY_RANGE,
    DEFAULT_VIETNAMESE_BIOS,
    generate_vietnamese_name,
    list_videos_in_folder,
)
from scripts.pipeline import reload_action_scripts, run_batch_pipeline


class ShardXAutopostApp:
    """Giao diện điều khiển trung tâm Autopost TikTok sử dụng nhân Chrome ShardX (không dùng GPMLogin)."""

    def __init__(self, root: tk.Tk, workspace_dir: Path):
        self.root = root
        self.workspace_dir = Path(workspace_dir).resolve()
        self.data_dir = self.workspace_dir / "data"
        self.profiles_dir = self.data_dir / "shardx_profiles"
        self.cloned_excel_path = self.workspace_dir / DEFAULT_CLONED_EXCEL_REL
        self.accounts_path = self.workspace_dir / "accounts.txt"
        self.proxies_path = self.workspace_dir / "proxies.txt"
        self.bios_path = self.data_dir / "bios.txt"
        self.settings_path = self.data_dir / "ui_settings.json"

        self.default_avatars_dir = self.data_dir / "avatars"
        self.default_videos_dir = self.data_dir / "videos"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.default_avatars_dir.mkdir(parents=True, exist_ok=True)
        self.default_videos_dir.mkdir(parents=True, exist_ok=True)

        if not self.bios_path.exists():
            self.bios_path.write_text("\n".join(DEFAULT_VIETNAMESE_BIOS) + "\n", encoding="utf-8")

        self.tracker = AutopostTracker(self.data_dir)
        self.ui_queue: queue.SimpleQueue = queue.SimpleQueue()
        self.stop_event = threading.Event()
        self.soft_stop_event = threading.Event()
        self.force_delete_event = threading.Event()
        self._session_lock = threading.Lock()
        self.active_mumu_info: dict | None = None
        self.active_proxy_relay = None
        self.worker_thread: threading.Thread | None = None
        self.manual_sessions: list = []
        self.checked_emails: set[str] = set()

        default_studio_apk = ""
        apk_dir = self.data_dir / "apk"
        if apk_dir.is_dir():
            found_st = next(
                (
                    p
                    for p in sorted(apk_dir.iterdir())
                    if p.is_file() and p.suffix.lower() in (".apk", ".xapk", ".apkm") and "studio" in p.name.lower()
                ),
                None,
            )
            if found_st is not None:
                default_studio_apk = str(found_st)

        # Biến trạng thái giao diện
        self.use_proxy_var = tk.BooleanVar(value=True)
        self.verify_ip_var = tk.BooleanVar(value=True)
        self.template_vm_var = tk.StringVar(value="0")
        self.delete_vm_after_var = tk.BooleanVar(value=True)
        self.studio_apk_var = tk.StringVar(value=default_studio_apk)
        self.tiktok_apk_var = tk.StringVar(
            value=str(DEFAULT_AUTOREGTIK_XAPK) if DEFAULT_AUTOREGTIK_XAPK.is_file() else ""
        )
        self.setup_profile_var = tk.BooleanVar(value=True)
        self.change_avatar_var = tk.BooleanVar(value=True)
        self.delete_avatar_var = tk.BooleanVar(value=False)
        self.avatars_dir_var = tk.StringVar(value=str(self.default_avatars_dir))
        self.change_name_var = tk.BooleanVar(value=True)
        self.sample_name_var = tk.StringVar(value=f"Ví dụ: {generate_vietnamese_name()}")
        self.change_bio_var = tk.BooleanVar(value=True)

        self.schedule_posts_var = tk.BooleanVar(value=True)
        self.videos_dir_var = tk.StringVar(value=str(self.default_videos_dir))
        self.videos_per_acc_var = tk.StringVar(value="3")
        self.start_time_var = tk.StringVar(value="")
        self.interval_min_var = tk.StringVar(value="25")
        self.interval_max_var = tk.StringVar(value="40")
        self.hashtags_var = tk.StringVar(value="#fyp #xuhuong")
        self.move_videos_var = tk.BooleanVar(value=True)
        self.delay_min_var = tk.StringVar(value=str(DEFAULT_DELAY_RANGE[0]))
        self.delay_max_var = tk.StringVar(value=str(DEFAULT_DELAY_RANGE[1]))
        self.keep_open_var = tk.BooleanVar(value=False)

        self.status_var = tk.StringVar(value="Sẵn sàng. Dán tài khoản (15 cột từ Excel AutoregTik) và bấm Chạy tự động.")
        self.accounts_summary_var = tk.StringVar(value="Chưa kiểm tra danh sách tài khoản.")
        self.videos_summary_var = tk.StringVar(value="")
        self.selection_summary_var = tk.StringVar(value="")

        self._load_settings()
        self._build_ui()
        self._load_initial_texts()
        self._refresh_tracker_table()
        self._update_folder_counts()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(200, self._poll_ui_queue)

    # ------------------------------------------------------------------
    # CẤU HÌNH LƯU TRỮ
    # ------------------------------------------------------------------
    def _load_settings(self) -> None:
        if not self.settings_path.is_file():
            return
        try:
            cfg = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(cfg, dict):
                return
            self.use_proxy_var.set(bool(cfg.get("use_proxy", True)))
            self.verify_ip_var.set(bool(cfg.get("verify_ip", True)))
            if cfg.get("template_vm"):
                self.template_vm_var.set(str(cfg["template_vm"]))
            self.delete_vm_after_var.set(bool(cfg.get("delete_vm_after", True)))
            st_apk = str(cfg.get("studio_apk") or "").strip()
            if st_apk and Path(st_apk).is_file():
                self.studio_apk_var.set(st_apk)
            tt_apk = str(cfg.get("tiktok_apk") or "").strip()
            if tt_apk and Path(tt_apk).is_file():
                self.tiktok_apk_var.set(tt_apk)
            self.setup_profile_var.set(bool(cfg.get("setup_profile", True)))
            self.change_avatar_var.set(bool(cfg.get("change_avatar", True)))
            self.delete_avatar_var.set(bool(cfg.get("delete_avatar", False)))
            avatars_val = str(cfg.get("avatars_dir") or "").strip()
            if avatars_val and Path(avatars_val).is_dir():
                self.avatars_dir_var.set(avatars_val)
            self.change_name_var.set(bool(cfg.get("change_name", True)))
            self.change_bio_var.set(bool(cfg.get("change_bio", True)))
            self.schedule_posts_var.set(bool(cfg.get("schedule_posts", True)))
            videos_val = str(cfg.get("videos_dir") or "").strip()
            if videos_val and Path(videos_val).is_dir():
                self.videos_dir_var.set(videos_val)
            self.videos_per_acc_var.set(str(cfg.get("videos_per_acc", "3")))
            self.start_time_var.set(str(cfg.get("start_time", "")))
            self.interval_min_var.set(str(cfg.get("interval_min", "25")))
            self.interval_max_var.set(str(cfg.get("interval_max", "40")))
            self.hashtags_var.set(str(cfg.get("hashtags", "#fyp #xuhuong")))
            self.move_videos_var.set(bool(cfg.get("move_videos", True)))
            delay_min = str(cfg.get("delay_min", DEFAULT_DELAY_RANGE[0]))
            delay_max = str(cfg.get("delay_max", DEFAULT_DELAY_RANGE[1]))
            if not cfg.get("delay_settings_version") and (delay_min, delay_max) == ("2.0", "6.0"):
                delay_min, delay_max = map(str, DEFAULT_DELAY_RANGE)
            self.delay_min_var.set(delay_min)
            self.delay_max_var.set(delay_max)
            self.keep_open_var.set(bool(cfg.get("keep_open", False)))
        except Exception:
            pass

    def _save_settings(self, silent: bool = False) -> None:
        payload = {
            "use_proxy": self.use_proxy_var.get(),
            "verify_ip": self.verify_ip_var.get(),
            "template_vm": self._selected_vm_index(),
            "delete_vm_after": self.delete_vm_after_var.get(),
            "studio_apk": self.studio_apk_var.get().strip(),
            "tiktok_apk": self.tiktok_apk_var.get().strip(),
            "setup_profile": self.setup_profile_var.get(),
            "change_avatar": self.change_avatar_var.get(),
            "delete_avatar": self.delete_avatar_var.get(),
            "avatars_dir": self.avatars_dir_var.get().strip(),
            "change_name": self.change_name_var.get(),
            "change_bio": self.change_bio_var.get(),
            "schedule_posts": self.schedule_posts_var.get(),
            "videos_dir": self.videos_dir_var.get().strip(),
            "videos_per_acc": self.videos_per_acc_var.get().strip(),
            "start_time": self.start_time_var.get().strip(),
            "interval_min": self.interval_min_var.get().strip(),
            "interval_max": self.interval_max_var.get().strip(),
            "hashtags": self.hashtags_var.get().strip(),
            "move_videos": self.move_videos_var.get(),
            "delay_min": self.delay_min_var.get().strip(),
            "delay_max": self.delay_max_var.get().strip(),
            "delay_settings_version": 1,
            "keep_open": self.keep_open_var.get(),
        }
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if hasattr(self, "bios_text"):
            bios_raw = self.bios_text.get("1.0", "end-1c").strip()
            self.bios_path.write_text((bios_raw + "\n") if bios_raw else "", encoding="utf-8")
        if not silent:
            self.status_var.set("Đã lưu toàn bộ cấu hình Hồ sơ, Lịch đăng và danh sách Tiểu sử.")

    # ------------------------------------------------------------------
    # XÂY DỰNG GIAO DIỆN
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.title("Autopost TikTok — MuMuPlayer 12 + Local Proxy Relay + TikTok Studio APK")
        self.root.geometry("1240x800")
        self.root.minsize(1020, 680)
        apply_theme(self.root)

        outer = ttk.Frame(self.root, padding=(16, 12))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(1, weight=1)

        # Header
        hdr = ttk.Frame(outer, style="Card.TFrame", padding=(16, 12))
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        hdr.columnconfigure(0, weight=1)

        ttk.Label(
            hdr,
            text="📱 Autopost TikTok — MuMuPlayer 12 + Local Proxy Relay + TikTok Studio",
            style="Title.TLabel",
        ).grid(row=0, column=0, sticky="w")

        mumu_badge = self._detect_mumu_badge()
        ttk.Label(hdr, text=mumu_badge, style="Pill.TLabel").grid(row=0, column=1, sticky="e")
        ttk.Label(
            hdr,
            text="Luồng tự động scripts/ (01 -> 08): Clone MuMu + Local Proxy Relay (ADB reverse riêng cho MuMu) ➔ Cài APK TikTok Studio ➔ Đăng nhập Email + OTP Chromium ẩn (độc lập, không đụng Chrome) ➔ Đổi Profile ➔ Lên lịch",
            style="Hint.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # Notebook
        self.tabs = ttk.Notebook(outer)
        self.tabs.grid(row=1, column=0, sticky="nsew")

        self._build_tab_accounts_proxies()
        self._build_tab_profile_schedule()
        self._build_tab_dashboard()

        # Footer status bar
        status_bar = ttk.Label(outer, textvariable=self.status_var, foreground=ACCENT)
        status_bar.grid(row=2, column=0, sticky="ew", pady=(8, 0))

    def _detect_mumu_badge(self) -> str:
        mumu_ok = find_mumu_manager() is not None
        m_txt = "MuMu12: OK" if mumu_ok else "MuMu12: Chưa thấy"
        return f"{m_txt} | Proxy MuMu: Local Relay + ADB"

    def _make_text_box(self, parent, height: int = 8) -> tk.Text:
        return tk.Text(
            parent,
            height=height,
            wrap="none",
            font=("Consolas", 9),
            undo=True,
            background=FIELD,
            foreground=TEXT,
            insertbackground=TEXT,
            selectbackground=SELECTED,
            selectforeground=TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT,
            padx=8,
            pady=6,
        )

    def _build_tab_accounts_proxies(self) -> None:
        tab = ttk.Frame(self.tabs, style="Panel.TFrame", padding=14)
        self.tabs.add(tab, text="1. Tài khoản & Proxy tĩnh")
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=2)
        tab.rowconfigure(0, weight=1)

        # Left: Accounts
        left = ttk.Frame(tab, style="Card.TFrame", padding=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)

        ttk.Label(left, text="Danh sách Tài khoản TikTok (accounts.txt)", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            left,
            text="Dán trực tiếp các dòng copy từ Excel AutoregTik (15 cột có Email, Mật khẩu, Thành công, Live, chuỗi OAuth Hotmail).",
            style="Hint.TLabel",
            wraplength=650,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 8))

        self.accounts_text = self._make_text_box(left, height=16)
        self.accounts_text.grid(row=2, column=0, sticky="nsew")
        acc_scroll = ttk.Scrollbar(left, orient="vertical", command=self.accounts_text.yview)
        acc_scroll.grid(row=2, column=1, sticky="ns")
        acc_xscroll = ttk.Scrollbar(left, orient="horizontal", command=self.accounts_text.xview)
        acc_xscroll.grid(row=3, column=0, sticky="ew")
        self.accounts_text.configure(yscrollcommand=acc_scroll.set, xscrollcommand=acc_xscroll.set)

        ttk.Label(left, textvariable=self.accounts_summary_var, style="Hint.TLabel").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(6, 6)
        )

        acc_btns = ttk.Frame(left, style="Card.TFrame")
        acc_btns.grid(row=5, column=0, columnspan=2, sticky="ew")
        ttk.Button(
            acc_btns,
            text="🔄 Clone mới nhất từ AutoregTik",
            style="Action.TButton",
            command=self.sync_from_autoregtik,
        ).pack(side="left", padx=(0, 6))
        ttk.Button(acc_btns, text="💾 Lưu accounts.txt", command=self.save_accounts_text).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(acc_btns, text="📂 Chọn file Excel khác…", command=self.import_from_excel).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(acc_btns, text="🔍 Kiểm tra dòng thỏa mãn", command=self.validate_accounts_preview).pack(
            side="left"
        )

        # Right: MuMuPlayer + APK + Static Proxies (Local Relay + ADB reverse)
        right = ttk.Frame(tab, style="Card.TFrame", padding=12)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(4, weight=1)

        ttk.Label(right, text="MuMuPlayer 12, APK & Proxy cục bộ (ADB reverse)", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )

        mumu_cfg = ttk.Frame(right, style="Card.TFrame")
        mumu_cfg.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 8))
        mumu_cfg.columnconfigure(1, weight=1)

        ttk.Label(mumu_cfg, text="Template VM:", style="Field.TLabel").grid(row=0, column=0, sticky="w", pady=2)
        self.vm_combo = ttk.Combobox(mumu_cfg, textvariable=self.template_vm_var, values=("0",), width=26)
        self.vm_combo.grid(row=0, column=1, sticky="ew", padx=(6, 4), pady=2)
        ttk.Button(mumu_cfg, text="🔄 Tải DS MuMu", command=self.refresh_mumu_vms).grid(row=0, column=2, pady=2)

        ttk.Label(mumu_cfg, text="APK Studio:", style="Field.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(mumu_cfg, textvariable=self.studio_apk_var).grid(row=1, column=1, sticky="ew", padx=(6, 4), pady=2)
        ttk.Button(mumu_cfg, text="Chọn…", command=self._choose_studio_apk).grid(row=1, column=2, pady=2)

        ttk.Label(mumu_cfg, text="APK TikTok:", style="Field.TLabel").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Entry(mumu_cfg, textvariable=self.tiktok_apk_var).grid(row=2, column=1, sticky="ew", padx=(6, 4), pady=2)
        ttk.Button(mumu_cfg, text="Chọn…", command=self._choose_tiktok_apk).grid(row=2, column=2, pady=2)

        ttk.Checkbutton(
            mumu_cfg,
            text="Tự động tắt & xóa máy ảo MuMu tạm sau khi xong mỗi tài khoản",
            variable=self.delete_vm_after_var,
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        ttk.Label(right, text="Proxy tĩnh (proxies.txt) gắn qua Local Relay + ADB:", style="Section.TLabel").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )
        ttk.Label(
            right,
            text="Mỗi dòng 1 proxy: ip:port, ip:port:user:pass hoặc socks5://user:pass@ip:port (xoay vòng từng acc).",
            style="Hint.TLabel",
            wraplength=420,
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 6))

        self.proxies_text = self._make_text_box(right, height=8)
        self.proxies_text.grid(row=4, column=0, sticky="nsew")
        prx_scroll = ttk.Scrollbar(right, orient="vertical", command=self.proxies_text.yview)
        prx_scroll.grid(row=4, column=1, sticky="ns")
        self.proxies_text.configure(yscrollcommand=prx_scroll.set)

        opts = ttk.Frame(right, style="Card.TFrame")
        opts.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        ttk.Checkbutton(
            opts,
            text="Gắn Proxy tĩnh từ proxies.txt riêng vào MuMuPlayer (Local Relay + ADB reverse giống AutoregTik, không dùng Proxifier/TunProxy, không ảnh hưởng Chrome)",
            variable=self.use_proxy_var,
        ).pack(anchor="w")
        ttk.Checkbutton(
            opts,
            text="Kiểm tra IP thoát thật trong MuMuPlayer trước khi mở TikTok",
            variable=self.verify_ip_var,
        ).pack(anchor="w", pady=(3, 0))

        prx_btns = ttk.Frame(right, style="Card.TFrame")
        prx_btns.grid(row=6, column=0, columnspan=2, sticky="ew")
        ttk.Button(prx_btns, text="💾 Lưu vào proxies.txt", style="Action.TButton", command=self.save_proxies_text).pack(
            side="left"
        )

    def _build_tab_profile_schedule(self) -> None:
        tab = ttk.Frame(self.tabs, style="Panel.TFrame", padding=14)
        self.tabs.add(tab, text="2. Hồ sơ (Avatar / Tên / Bio) & Lịch đăng")
        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(0, weight=1)

        # Left: Profile Customization
        prof = ttk.Frame(tab, style="Card.TFrame", padding=14)
        prof.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        prof.columnconfigure(0, weight=1)
        prof.rowconfigure(8, weight=1)

        ttk.Label(prof, text="Cập nhật Profile sau khi đăng nhập", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )

        ttk.Checkbutton(
            prof,
            text="Sử dụng tạo / cập nhật Profile (thay Avatar, Tên & Bio) — bỏ tick = giữ nguyên Profile hiện tại",
            variable=self.setup_profile_var,
            command=self._sync_profile_controls_state,
        ).grid(row=1, column=0, sticky="w", pady=(0, 10))

        self.chk_avatar = ttk.Checkbutton(
            prof,
            text="1. Thay Ảnh đại diện (Avatar) ngẫu nhiên từ thư mục:",
            variable=self.change_avatar_var,
        )
        self.chk_avatar.grid(row=2, column=0, sticky="w")

        av_row = ttk.Frame(prof, style="Card.TFrame")
        av_row.grid(row=3, column=0, sticky="ew", pady=(4, 4))
        av_row.columnconfigure(0, weight=1)
        self.ent_avatars_dir = ttk.Entry(av_row, textvariable=self.avatars_dir_var)
        self.ent_avatars_dir.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_choose_avatars = ttk.Button(av_row, text="Chọn…", command=self._choose_avatars_dir)
        self.btn_choose_avatars.grid(row=0, column=1, padx=(0, 4))
        ttk.Button(av_row, text="Mở", command=lambda: self._open_folder(self.avatars_dir_var.get())).grid(row=0, column=2)

        self.chk_delete_avatar = ttk.Checkbutton(
            prof,
            text="Xóa ảnh gốc sau khi đã dùng cho 1 tài khoản (tránh trùng avatar)",
            variable=self.delete_avatar_var,
        )
        self.chk_delete_avatar.grid(row=4, column=0, sticky="w", pady=(0, 10))

        name_row = ttk.Frame(prof, style="Card.TFrame")
        name_row.grid(row=5, column=0, sticky="ew", pady=(0, 10))
        self.chk_name = ttk.Checkbutton(
            name_row,
            text="2. Đổi Tên hiển thị (Name) ngẫu nhiên tiếng Việt",
            variable=self.change_name_var,
        )
        self.chk_name.pack(side="left")
        self.btn_random_name = ttk.Button(
            name_row,
            text="🎲 Random thử",
            command=lambda: self.sample_name_var.set(f"Ví dụ: {generate_vietnamese_name()}"),
        )
        self.btn_random_name.pack(side="left", padx=8)
        ttk.Label(name_row, textvariable=self.sample_name_var, style="Hint.TLabel").pack(side="left")

        self.chk_bio = ttk.Checkbutton(
            prof,
            text="3. Đổi Tiểu sử (Bio) ngẫu nhiên tiếng Việt (mỗi dòng 1 tiểu sử <= 80 ký tự):",
            variable=self.change_bio_var,
        )
        self.chk_bio.grid(row=6, column=0, sticky="w")

        self.bios_text = self._make_text_box(prof, height=9)
        self.bios_text.grid(row=8, column=0, sticky="nsew", pady=(6, 0))
        self._sync_profile_controls_state()

        # Right: TikTok Studio Native Scheduling + Anti-bot delay
        sched = ttk.Frame(tab, style="Card.TFrame", padding=14)
        sched.grid(row=0, column=1, sticky="nsew")
        sched.columnconfigure(1, weight=1)

        ttk.Label(sched, text="Lên lịch đăng video (TikTok Studio Schedule)", style="Section.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        ttk.Checkbutton(
            sched,
            text="Bắt đầu lên lịch đăng video sau khi cập nhật xong Profile",
            variable=self.schedule_posts_var,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 8))

        ttk.Label(sched, text="Thư mục Video:", style="Field.TLabel").grid(row=2, column=0, sticky="w", pady=4)
        vid_row = ttk.Frame(sched, style="Card.TFrame")
        vid_row.grid(row=2, column=1, columnspan=2, sticky="ew", pady=4)
        vid_row.columnconfigure(0, weight=1)
        ttk.Entry(vid_row, textvariable=self.videos_dir_var).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ttk.Button(vid_row, text="Chọn…", command=self._choose_videos_dir).grid(row=0, column=1, padx=(0, 4))
        ttk.Button(vid_row, text="Mở", command=lambda: self._open_folder(self.videos_dir_var.get())).grid(row=0, column=2)

        ttk.Label(sched, textvariable=self.videos_summary_var, style="Hint.TLabel").grid(
            row=3, column=1, columnspan=2, sticky="w", pady=(0, 6)
        )

        ttk.Label(sched, text="Số video / tài khoản:", style="Field.TLabel").grid(row=4, column=0, sticky="w", pady=5)
        ttk.Entry(sched, textvariable=self.videos_per_acc_var, width=10).grid(row=4, column=1, sticky="w", pady=5)

        ttk.Label(sched, text="Giờ hẹn bài đầu:", style="Field.TLabel").grid(row=5, column=0, sticky="w", pady=5)
        st_row = ttk.Frame(sched, style="Card.TFrame")
        st_row.grid(row=5, column=1, columnspan=2, sticky="ew", pady=5)
        ttk.Entry(st_row, textvariable=self.start_time_var, width=18).pack(side="left", padx=(0, 8))
        ttk.Label(st_row, text="DD/MM/YYYY HH:MM (trống = Hiện tại + 30p)", style="Hint.TLabel").pack(side="left")

        ttk.Label(sched, text="Khoảng cách giữa 2 bài:", style="Field.TLabel").grid(row=6, column=0, sticky="w", pady=5)
        gap_row = ttk.Frame(sched, style="Card.TFrame")
        gap_row.grid(row=6, column=1, columnspan=2, sticky="w", pady=5)
        ttk.Entry(gap_row, textvariable=self.interval_min_var, width=7).pack(side="left")
        ttk.Label(gap_row, text="đến", style="Hint.TLabel").pack(side="left", padx=6)
        ttk.Entry(gap_row, textvariable=self.interval_max_var, width=7).pack(side="left")
        ttk.Label(gap_row, text="phút (tự làm tròn bội số 5 phút)", style="Hint.TLabel").pack(side="left", padx=(8, 0))

        ttk.Label(sched, text="Hashtag / Mô tả:", style="Field.TLabel").grid(row=7, column=0, sticky="w", pady=5)
        ttk.Entry(sched, textvariable=self.hashtags_var).grid(row=7, column=1, columnspan=2, sticky="ew", pady=5)

        ttk.Checkbutton(
            sched,
            text="Chuyển video đã lên lịch sang thư mục con _scheduled/ (tránh đăng trùng)",
            variable=self.move_videos_var,
        ).grid(row=8, column=0, columnspan=3, sticky="w", pady=(6, 12))

        ttk.Separator(sched, orient="horizontal").grid(row=9, column=0, columnspan=3, sticky="ew", pady=8)

        ttk.Label(sched, text="Chống nhận diện Bot (Random Delay):", style="Section.TLabel").grid(
            row=10, column=0, columnspan=3, sticky="w", pady=(2, 6)
        )
        delay_row = ttk.Frame(sched, style="Card.TFrame")
        delay_row.grid(row=11, column=0, columnspan=3, sticky="w")
        ttk.Label(delay_row, text="Nghỉ ngẫu nhiên từ", style="Hint.TLabel").pack(side="left")
        ttk.Entry(delay_row, textvariable=self.delay_min_var, width=6).pack(side="left", padx=6)
        ttk.Label(delay_row, text="đến", style="Hint.TLabel").pack(side="left")
        ttk.Entry(delay_row, textvariable=self.delay_max_var, width=6).pack(side="left", padx=6)
        ttk.Label(delay_row, text="giây sau MỖI thao tác & giữa mỗi script", style="Hint.TLabel").pack(side="left")

        ttk.Checkbutton(
            sched,
            text="Giữ máy ảo MuMuPlayer mở sau khi chạy xong (để kiểm tra thủ công)",
            variable=self.keep_open_var,
        ).grid(row=12, column=0, columnspan=3, sticky="w", pady=(8, 12))

        ttk.Button(
            sched,
            text="💾 Lưu toàn bộ cấu hình Hồ sơ & Lịch đăng",
            style="Action.TButton",
            command=self._save_settings,
        ).grid(row=13, column=0, columnspan=3, sticky="w")

    def _build_tab_dashboard(self) -> None:
        tab = ttk.Frame(self.tabs, style="Panel.TFrame", padding=14)
        self.tabs.add(tab, text="3. Chạy tự động & Theo dõi tiến độ")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(2, weight=3)
        tab.rowconfigure(4, weight=2)

        # Action buttons bar
        bar = ttk.Frame(tab, style="Card.TFrame", padding=10)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.btn_run_all = ttk.Button(
            bar,
            text="▶ CHẠY TỰ ĐỘNG HÀNG LOẠT (MuMuPlayer)",
            style="Action.TButton",
            command=lambda: self.start_batch(limit=0),
        )
        self.btn_run_all.pack(side="left", padx=(0, 8))

        self.btn_run_one = ttk.Button(
            bar,
            text="▶ Chạy thử 1 acc đầu",
            command=lambda: self.start_batch(limit=1),
        )
        self.btn_run_one.pack(side="left", padx=(0, 8))

        self.btn_pause_stop = ttk.Button(
            bar,
            text="⏸ Dừng tạm thời",
            command=self.request_soft_stop,
            state="disabled",
        )
        self.btn_pause_stop.pack(side="left", padx=(0, 8))

        self.btn_hard_stop = ttk.Button(
            bar,
            text="⏹ Dừng hẳn & Xóa MuMu",
            style="Danger.TButton",
            command=self.request_hard_stop,
            state="disabled",
        )
        self.btn_hard_stop.pack(side="left", padx=(0, 14))

        self.btn_reopen = ttk.Button(
            bar,
            text="📱 Mở Template MuMu",
            command=self.reopen_selected_account,
        )
        self.btn_reopen.pack(side="left", padx=(0, 8))

        ttk.Button(
            bar,
            text="📊 Mở Excel Report (.xlsx)",
            style="Action.TButton",
            command=self.open_excel_report,
        ).pack(side="right")

        ttk.Button(
            bar,
            text="📑 Mở Tracker chi tiết",
            command=self.open_excel_tracker,
        ).pack(side="right", padx=(0, 8))

        # Multi-select & delete toolbar
        sel_bar = ttk.Frame(tab, style="Card.TFrame", padding=(10, 6))
        sel_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self.btn_select_failed = ttk.Button(
            sel_bar,
            text="☑ Chọn tất cả acc Lỗi",
            command=self.select_failed_accounts,
        )
        self.btn_select_failed.pack(side="left", padx=(0, 8))

        self.btn_toggle_all = ttk.Button(
            sel_bar,
            text="☑ Chọn tất cả / Bỏ chọn",
            command=self.toggle_select_all_accounts,
        )
        self.btn_toggle_all.pack(side="left", padx=(0, 8))

        self.btn_delete_selected = ttk.Button(
            sel_bar,
            text="🗑 Xóa tài khoản đã chọn",
            style="Danger.TButton",
            command=self.delete_selected_accounts,
        )
        self.btn_delete_selected.pack(side="left", padx=(0, 12))

        ttk.Label(sel_bar, textvariable=self.selection_summary_var, style="Hint.TLabel").pack(side="right")

        # Tracker Treeview (multi-select + checkbox column)
        table_frame = ttk.Frame(tab, style="Card.TFrame")
        table_frame.grid(row=2, column=0, sticky="nsew")
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        cols = (
            "select",
            "email",
            "username",
            "last_login",
            "scheduled",
            "last_sched",
            "followers",
            "likes",
            "stage",
            "status",
        )
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")
        headings = [
            ("select", "☐", 42, False, "center"),
            ("email", "Email", 190, True, "w"),
            ("username", "Username", 120, False, "w"),
            ("last_login", "Đăng nhập cuối", 135, False, "w"),
            ("scheduled", "Video lần cuối", 95, False, "w"),
            ("last_sched", "Ngày cuối lên lịch", 135, False, "w"),
            ("followers", "Follow", 75, False, "w"),
            ("likes", "Tym", 75, False, "w"),
            ("stage", "Bước đang chạy", 145, False, "w"),
            ("status", "Trạng thái", 100, False, "w"),
        ]
        for key, title, width, stretch, anchor in headings:
            if key == "select":
                self.tree.heading(key, text=title, anchor=anchor, command=self.toggle_select_all_accounts)
            else:
                self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=width, minwidth=36 if key == "select" else 68, stretch=stretch, anchor=anchor)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_selection_summary())
        self.tree.bind("<Delete>", lambda _e: self.delete_selected_accounts())
        self.tree.bind("<Control-a>", self._on_tree_select_all_hotkey)
        self.tree.bind("<Control-A>", self._on_tree_select_all_hotkey)

        self.tree.grid(row=0, column=0, sticky="nsew")
        t_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        t_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=t_scroll.set)

        ttk.Label(tab, text="Nhật ký thực thi trực tiếp (scripts/ 01 -> 08):", style="Field.TLabel").grid(
            row=3, column=0, sticky="w", pady=(10, 4)
        )

        log_frame = ttk.Frame(tab, style="Card.TFrame")
        log_frame.grid(row=4, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_box = self._make_text_box(log_frame, height=9)
        self.log_box.configure(state="disabled", wrap="word")
        self.log_box.grid(row=0, column=0, sticky="nsew")
        l_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        l_scroll.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=l_scroll.set)

    # ------------------------------------------------------------------
    # TẢI & KIỂM TRA DỮ LIỆU
    # ------------------------------------------------------------------
    def _load_initial_texts(self) -> None:
        if not self.cloned_excel_path.is_file() and AUTOREGTIK_DEFAULT_EXCEL.is_file():
            try:
                clone_excel_from_autoregtik(self.workspace_dir, AUTOREGTIK_DEFAULT_EXCEL)
            except Exception:
                pass

        if self.accounts_path.is_file() and self.accounts_path.read_text(encoding="utf-8-sig").strip():
            self.accounts_text.delete("1.0", "end")
            self.accounts_text.insert("1.0", self.accounts_path.read_text(encoding="utf-8-sig"))
        elif self.cloned_excel_path.is_file():
            try:
                accounts, _ = read_accounts_from_excel(self.cloned_excel_path)
                lines = [acc.to_tsv_line() for acc in accounts]
                self.accounts_text.delete("1.0", "end")
                if lines:
                    self.accounts_text.insert("1.0", "\n".join(lines) + "\n")
            except Exception:
                pass

        if self.proxies_path.is_file():
            self.proxies_text.delete("1.0", "end")
            self.proxies_text.insert("1.0", self.proxies_path.read_text(encoding="utf-8-sig"))
        if self.bios_path.is_file():
            self.bios_text.delete("1.0", "end")
            self.bios_text.insert("1.0", self.bios_path.read_text(encoding="utf-8-sig"))
        self.validate_accounts_preview(silent=True)

    def sync_from_autoregtik(self) -> None:
        try:
            cloned = clone_excel_from_autoregtik(self.workspace_dir, AUTOREGTIK_DEFAULT_EXCEL)
            accounts, skipped = read_accounts_from_excel(cloned)
        except Exception as err:
            messagebox.showerror("Không clone được Excel từ AutoregTik", str(err), parent=self.root)
            return
        lines = [acc.to_tsv_line() for acc in accounts]
        self.accounts_text.delete("1.0", "end")
        if lines:
            self.accounts_text.insert("1.0", "\n".join(lines) + "\n")
        self.save_accounts_text()
        self.status_var.set(
            f"Đã clone {cloned.name} vào input_accounts/ -> lấy được {len(accounts)} tài khoản thỏa mãn (bỏ qua {len(skipped)} dòng lỗi)."
        )

    def _sync_profile_controls_state(self) -> None:
        enabled = self.setup_profile_var.get()
        w_state = "normal" if enabled else "disabled"
        for widget in (
            self.chk_avatar,
            self.ent_avatars_dir,
            self.btn_choose_avatars,
            self.chk_delete_avatar,
            self.chk_name,
            self.btn_random_name,
            self.chk_bio,
            self.bios_text,
        ):
            try:
                widget.configure(state=w_state)
            except Exception:
                pass

    def _update_folder_counts(self) -> None:
        vids = list_videos_in_folder(Path(self.videos_dir_var.get().strip())) if self.videos_dir_var.get().strip() else []
        self.videos_summary_var.set(f"Hiện có {len(vids)} video hợp lệ trong thư mục (chọn ngẫu nhiên).")

    def _selected_vm_index(self) -> str:
        raw = (self.template_vm_var.get() or "0").strip()
        if raw.startswith("#"):
            raw = raw[1:].split("—", 1)[0].split(" ", 1)[0].strip()
        return raw or "0"

    def refresh_mumu_vms(self) -> None:
        def _worker():
            try:
                ctrl = MuMuController()
                vms = ctrl.list_vms()
                labels = [vm.display_label for vm in vms] if vms else ["0"]
                self.ui_queue.put(("mumu_vms", labels))
                self.ui_queue.put(("log", f"Đã tải {len(vms)} máy ảo MuMuPlayer."))
            except Exception as err:
                self.ui_queue.put(("log", f"❌ Không tải được danh sách MuMuPlayer: {err}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _choose_studio_apk(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn file APK / XAPK TikTok Studio",
            filetypes=[("Android Package", "*.apk *.xapk *.apkm"), ("All files", "*.*")],
        )
        if chosen:
            self.studio_apk_var.set(chosen)

    def _choose_tiktok_apk(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn file APK / XAPK TikTok (dự phòng)",
            filetypes=[("Android Package", "*.apk *.xapk *.apkm"), ("All files", "*.*")],
        )
        if chosen:
            self.tiktok_apk_var.set(chosen)

    def _choose_avatars_dir(self) -> None:
        chosen = filedialog.askdirectory(parent=self.root, title="Chọn thư mục chứa ảnh đại diện (Avatar)")
        if chosen:
            self.avatars_dir_var.set(chosen)

    def _choose_videos_dir(self) -> None:
        chosen = filedialog.askdirectory(parent=self.root, title="Chọn thư mục chứa Video cần lên lịch")
        if chosen:
            self.videos_dir_var.set(chosen)
            self._update_folder_counts()

    def _open_folder(self, folder_str: str) -> None:
        target = Path(folder_str.strip()) if folder_str.strip() else self.data_dir
        target.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(target))

    def save_accounts_text(self) -> bool:
        raw = self.accounts_text.get("1.0", "end-1c")
        self.accounts_path.write_text((raw.rstrip() + "\n") if raw.strip() else "", encoding="utf-8")
        return self.validate_accounts_preview(silent=False)

    def save_proxies_text(self) -> bool:
        raw = self.proxies_text.get("1.0", "end-1c")
        try:
            proxies = parse_proxies_text(raw)
        except ValueError as err:
            messagebox.showerror("Lỗi định dạng Proxy", str(err), parent=self.root)
            return False
        self.proxies_path.write_text((raw.rstrip() + "\n") if raw.strip() else "", encoding="utf-8")
        self.status_var.set(f"Đã lưu {len(proxies)} proxy tĩnh hợp lệ vào proxies.txt.")
        return True

    def import_from_excel(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn file accounts_tracker.xlsx từ AutoregTik",
            filetypes=[("Excel Workbook", "*.xlsx *.xlsm")],
        )
        if not file_path:
            return
        try:
            accounts, skipped = read_accounts_from_excel(file_path)
        except Exception as err:
            messagebox.showerror("Không đọc được file Excel", str(err), parent=self.root)
            return
        lines = [acc.raw_line for acc in accounts if acc.raw_line]
        self.accounts_text.delete("1.0", "end")
        if lines:
            self.accounts_text.insert("1.0", "\n".join(lines) + "\n")
        self.save_accounts_text()
        self.status_var.set(
            f"Đã nạp {len(accounts)} tài khoản thỏa mãn từ {Path(file_path).name} (bỏ qua {len(skipped)} dòng)."
        )

    def validate_accounts_preview(self, silent: bool = False) -> bool:
        raw = self.accounts_text.get("1.0", "end-1c")
        accounts, skipped = parse_accounts_text(raw)
        with_oauth = sum(1 for a in accounts if a.clean_oauth_line)
        msg = (
            f"Tìm thấy {len(accounts)} tài khoản thỏa mãn "
            f"({with_oauth}/{len(accounts)} dòng có sẵn chuỗi OAuth Server V2) · Bỏ qua {len(skipped)} dòng."
        )
        self.accounts_summary_var.set(msg)
        if not silent:
            self.status_var.set(msg)
        return len(accounts) > 0

    # ------------------------------------------------------------------
    # CHẠY PIPELINE TRÊN LUỒNG NỀN
    # ------------------------------------------------------------------
    def _append_ui_log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{stamp}] {text}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.status_var.set(text)

    def _get_target_selected_emails(self) -> list[str]:
        if self.checked_emails:
            return [iid for iid in self.tree.get_children() if iid in self.checked_emails]
        return list(self.tree.selection())

    def _update_selection_summary(self) -> None:
        all_iids = list(self.tree.get_children())
        total = len(all_iids)
        completed_cnt = sum(1 for iid in all_iids if self.tracker.is_completed(iid))
        failed_cnt = sum(1 for iid in all_iids if self.tracker.is_failed(iid))
        checked_cnt = sum(1 for iid in all_iids if iid in self.checked_emails)
        selected_cnt = len(self.tree.selection())
        chosen_cnt = checked_cnt if checked_cnt > 0 else selected_cnt

        all_checked = total > 0 and checked_cnt == total
        self.tree.heading("select", text="☑" if all_checked else "☐", anchor="center")
        self.selection_summary_var.set(
            f"Tổng: {total} | Hoàn tất: {completed_cnt} | Lỗi: {failed_cnt} | Đang chọn: {chosen_cnt} (tích ô ☐ hoặc Ctrl/Shift+Click)"
        )

    def _on_tree_click(self, event) -> str | None:
        region = self.tree.identify_region(event.x, event.y)
        col = self.tree.identify_column(event.x)
        if region == "cell" and col == "#1":
            iid = self.tree.identify_row(event.y)
            if iid:
                if iid in self.checked_emails:
                    self.checked_emails.remove(iid)
                    mark = "☐"
                else:
                    self.checked_emails.add(iid)
                    mark = "☑"
                vals = list(self.tree.item(iid, "values"))
                if vals:
                    vals[0] = mark
                    self.tree.item(iid, values=vals)
                self._update_selection_summary()
                return "break"
        return None

    def _on_tree_select_all_hotkey(self, _event=None) -> str:
        all_iids = list(self.tree.get_children())
        if all_iids:
            self.checked_emails = set(all_iids)
            self.tree.selection_set(all_iids)
            self._refresh_tracker_table()
        return "break"

    def select_failed_accounts(self) -> None:
        all_iids = list(self.tree.get_children())
        failed_iids = [iid for iid in all_iids if self.tracker.is_failed(iid)]
        if not failed_iids:
            messagebox.showinfo(
                "Không có tài khoản lỗi",
                "Hiện không có tài khoản nào ở trạng thái Lỗi / Thất bại trong bảng.",
                parent=self.root,
            )
            return
        self.checked_emails = set(failed_iids)
        self._refresh_tracker_table()
        self.tree.selection_set(failed_iids)
        self._update_selection_summary()
        self.status_var.set(f"Đã chọn {len(failed_iids)} tài khoản bị Lỗi. Bấm '🗑 Xóa tài khoản đã chọn' để chạy lại.")

    def toggle_select_all_accounts(self) -> None:
        all_iids = list(self.tree.get_children())
        if not all_iids:
            return
        if len(self.checked_emails) == len(all_iids) and all(iid in self.checked_emails for iid in all_iids):
            self.checked_emails.clear()
            self.tree.selection_remove(*self.tree.selection())
        else:
            self.checked_emails = set(all_iids)
            self.tree.selection_set(all_iids)
        self._refresh_tracker_table()

    def delete_selected_accounts(self) -> None:
        if self.worker_thread is not None and self.worker_thread.is_alive():
            messagebox.showwarning(
                "Đang chạy tự động",
                "Hãy đợi luồng hiện tại chạy xong hoặc bấm 'Dừng tạm thời' / 'Dừng hẳn & Xóa MuMu' trước khi xóa tài khoản.",
                parent=self.root,
            )
            return

        targets = self._get_target_selected_emails()
        if not targets:
            messagebox.showinfo(
                "Chưa chọn tài khoản",
                "Hãy tích chọn (cột ☐) hoặc bôi đen (Ctrl+Click / Shift+Click) ít nhất 1 tài khoản trong bảng để xóa.",
                parent=self.root,
            )
            return

        failed_cnt = sum(1 for em in targets if self.tracker.is_failed(em))
        completed_cnt = sum(1 for em in targets if self.tracker.is_completed(em))
        msg_lines = [f"Bạn có chắc chắn muốn xóa {len(targets)} tài khoản đã chọn khỏi bảng tiến độ & Excel?"]
        if failed_cnt:
            msg_lines.append(f"• {failed_cnt} tài khoản Lỗi: sau khi xóa có thể chạy lại ở lần chạy tiếp theo.")
        if completed_cnt:
            msg_lines.append(
                f"• ⚠️ Có {completed_cnt} tài khoản ĐÃ HOÀN TẤT: nếu xóa, hệ thống sẽ không còn ghi nhớ đã hoàn tất và có thể chạy lại."
            )
        if not messagebox.askyesno("Xác nhận xóa tài khoản", "\n".join(msg_lines), parent=self.root):
            return

        deleted, excel_ok = self.tracker.delete_records(targets)
        self.checked_emails.difference_update(targets)
        self._refresh_tracker_table()
        self._append_ui_log(
            f"🗑 Đã xóa {deleted} tài khoản khỏi bảng tiến độ & Excel (các tài khoản lỗi đã xóa sẽ chạy lại ở lần sau)."
        )
        if not excel_ok:
            messagebox.showwarning(
                "File Excel đang mở",
                "Đã xóa khỏi danh sách theo dõi nhưng chưa ghi đè được file .xlsx vì file Excel đang được mở bởi chương trình khác.",
                parent=self.root,
            )

    def _refresh_tracker_table(self) -> None:
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        records = self.tracker.all_records()
        valid_emails = {rec["email"] for rec in records}
        self.checked_emails.intersection_update(valid_emails)

        for rec in records:
            iid = rec["email"]
            last_cnt = int(rec.get("last_scheduled_count", rec.get("scheduled_count", 0)) or 0)
            followers_val = rec.get("followers_count")
            likes_val = rec.get("likes_count")
            mark = "☑" if iid in self.checked_emails else "☐"
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(
                    mark,
                    rec.get("email", ""),
                    rec.get("username", ""),
                    rec.get("last_login_at", ""),
                    f"{last_cnt} bài",
                    rec.get("last_scheduled_date", ""),
                    str(followers_val) if followers_val is not None else "",
                    str(likes_val) if likes_val is not None else "",
                    rec.get("stage", ""),
                    rec.get("status", ""),
                ),
            )
        restore_sel = [iid for iid in self.tree.get_children() if iid in selected]
        if restore_sel:
            self.tree.selection_set(restore_sel)
        self._update_selection_summary()

    def _has_open_temp_resources(self) -> bool:
        with self._session_lock:
            return self.active_mumu_info is not None or self.active_proxy_relay is not None

    def _on_mumu_ready(self, info: dict | None) -> None:
        with self._session_lock:
            self.active_mumu_info = dict(info) if isinstance(info, dict) else None
        self.ui_queue.put(("refresh_stop_buttons", None))

    def _on_proxy_relay_ready(self, relay) -> None:
        with self._session_lock:
            self.active_proxy_relay = relay
        self.ui_queue.put(("refresh_stop_buttons", None))

    def _refresh_stop_buttons(self) -> None:
        running = bool(self.worker_thread is not None and self.worker_thread.is_alive())
        self.btn_pause_stop.configure(state="normal" if running else "disabled")
        self.btn_hard_stop.configure(
            state="normal" if (running or self._has_open_temp_resources()) else "disabled"
        )

    def _cleanup_active_resources(self) -> None:
        with self._session_lock:
            mumu_info = self.active_mumu_info
            proxy_relay = self.active_proxy_relay
            self.active_mumu_info = None
            self.active_proxy_relay = None

        log_fn = lambda msg: self.ui_queue.put(("log", msg))
        if mumu_info is not None:
            session = mumu_info.get("session")
            controller = mumu_info.get("controller")
            vm_index = str(mumu_info.get("vm_index") or "").strip()
            tpl_index = str(mumu_info.get("template_index") or "0").strip()
            if session is not None:
                try:
                    session.close(keep_open=False, force_delete=True, on_progress=log_fn)
                except Exception as err:
                    log_fn(f"⚠️ Lỗi khi xóa máy ảo MuMu #{vm_index}: {err}")
            elif controller is not None and vm_index:
                try:
                    if vm_index != tpl_index:
                        controller.shutdown_and_delete_vm(vm_index, on_progress=log_fn)
                    else:
                        controller.shutdown_vm(vm_index, on_progress=log_fn)
                except Exception as err:
                    log_fn(f"⚠️ Lỗi khi xóa máy ảo MuMu #{vm_index}: {err}")

        if proxy_relay is not None:
            try:
                proxy_relay.close()
            except Exception:
                pass

    def _set_running_ui(self, running: bool) -> None:
        self.btn_run_all.configure(state="disabled" if running else "normal")
        self.btn_run_one.configure(state="disabled" if running else "normal")
        self.btn_reopen.configure(state="disabled" if running else "normal")
        self.btn_delete_selected.configure(state="disabled" if running else "normal")
        self.btn_select_failed.configure(state="disabled" if running else "normal")
        self.btn_toggle_all.configure(state="disabled" if running else "normal")
        self.btn_pause_stop.configure(state="normal" if running else "disabled")
        self.btn_hard_stop.configure(
            state="normal" if (running or self._has_open_temp_resources()) else "disabled"
        )

    def start_batch(self, limit: int = 0) -> None:
        if self.worker_thread is not None and self.worker_thread.is_alive():
            return

        self._save_settings(silent=True)
        self.save_accounts_text()
        accounts, _ = parse_accounts_text(self.accounts_text.get("1.0", "end-1c"))
        if not accounts:
            messagebox.showwarning(
                "Chưa có tài khoản thỏa mãn",
                "Hãy dán ít nhất 1 dòng tài khoản TikTok hợp lệ ở Tab 1 trước khi chạy.",
                parent=self.root,
            )
            self.tabs.select(0)
            return

        # So sánh danh sách tài khoản với lịch sử đã chạy trong Tracker:
        # - Thành công (Hoàn tất): không bao giờ chạy lại
        # - Đang Lỗi: tạm bỏ qua cho tới khi người dùng xóa khỏi Tab 3 để chạy lại
        runnable, skipped_completed, skipped_failed = self.tracker.filter_runnable_accounts(accounts)
        if not runnable:
            messagebox.showinfo(
                "Không có tài khoản cần chạy mới",
                f"Đã so sánh {len(accounts)} tài khoản từ Tab 1:\n"
                f"• Bỏ qua {len(skipped_completed)} tài khoản đã Hoàn tất (không chạy lại).\n"
                f"• Bỏ qua {len(skipped_failed)} tài khoản đang Lỗi.\n\n"
                "Nếu muốn chạy lại các tài khoản bị Lỗi, hãy chọn và xóa chúng trong bảng ở Tab 3.",
                parent=self.root,
            )
            self.tabs.select(2)
            return

        if limit > 0:
            runnable = runnable[:limit]

        use_proxy = self.use_proxy_var.get()
        proxies = []
        if use_proxy:
            if not self.save_proxies_text():
                self.tabs.select(0)
                return
            proxies = parse_proxies_text(self.proxies_text.get("1.0", "end-1c"))
            if not proxies:
                messagebox.showwarning(
                    "Thiếu Proxy tĩnh",
                    "Bạn đang bật 'Gắn Proxy tĩnh' nhưng danh sách proxies.txt trống.\n"
                    "Hãy nhập proxy vào ô bên phải Tab 1 (hoặc bỏ tick để chạy mạng trực tiếp).",
                    parent=self.root,
                )
                self.tabs.select(0)
                return

        try:
            vids_per_acc = max(1, int(self.videos_per_acc_var.get().strip()))
            int_min = max(5, int(self.interval_min_var.get().strip()))
            int_max = max(int_min, int(self.interval_max_var.get().strip()))
            d_min = max(0.5, float(self.delay_min_var.get().strip()))
            d_max = max(d_min, float(self.delay_max_var.get().strip()))
        except ValueError:
            messagebox.showerror(
                "Thông số không hợp lệ",
                "Kiểm tra lại Số video/tài khoản, Khoảng cách phút và Độ trễ giây ở Tab 2.",
                parent=self.root,
            )
            self.tabs.select(1)
            return

        start_dt = None
        if self.start_time_var.get().strip():
            try:
                start_dt = datetime.strptime(self.start_time_var.get().strip(), "%d/%m/%Y %H:%M")
            except ValueError:
                messagebox.showerror(
                    "Sai định dạng ngày giờ",
                    "Nhập Giờ hẹn bài đầu theo mẫu DD/MM/YYYY HH:MM (hoặc để trống để tự tính hiện tại + 30 phút).",
                    parent=self.root,
                )
                self.tabs.select(1)
                return

        self.tabs.select(2)
        if skipped_completed or skipped_failed:
            self._append_ui_log(
                f"🔍 So sánh tài khoản: chạy {len(runnable)} acc | "
                f"bỏ qua {len(skipped_completed)} acc đã Hoàn tất | "
                f"bỏ qua {len(skipped_failed)} acc đang Lỗi (xóa acc Lỗi nếu muốn chạy lại)."
            )
        self.stop_event.clear()
        self.soft_stop_event.clear()
        self.force_delete_event.clear()
        reload_action_scripts()
        self._set_running_ui(True)

        setup_profile = self.setup_profile_var.get()
        st_apk_str = self.studio_apk_var.get().strip()
        tt_apk_str = self.tiktok_apk_var.get().strip()
        kwargs = dict(
            accounts=runnable,
            data_dir=self.data_dir,
            profiles_root=self.profiles_dir,
            proxies=proxies,
            use_proxy=use_proxy,
            verify_proxy_ip=self.verify_ip_var.get(),
            template_vm_index=self._selected_vm_index(),
            delete_vm_after=self.delete_vm_after_var.get(),
            tiktok_studio_apk=Path(st_apk_str) if st_apk_str else None,
            tiktok_apk=Path(tt_apk_str) if tt_apk_str else None,
            enable_setup_profile=setup_profile,
            enable_change_avatar=setup_profile and self.change_avatar_var.get(),
            avatars_dir=Path(self.avatars_dir_var.get().strip()) if self.avatars_dir_var.get().strip() else None,
            delete_avatar_after_use=self.delete_avatar_var.get(),
            enable_change_name=setup_profile and self.change_name_var.get(),
            enable_change_bio=setup_profile and self.change_bio_var.get(),
            bios_file=self.bios_path,
            enable_schedule_posts=self.schedule_posts_var.get(),
            random_video_order=True,
            videos_dir=Path(self.videos_dir_var.get().strip()) if self.videos_dir_var.get().strip() else None,
            videos_per_account=vids_per_acc,
            schedule_start_time=start_dt,
            interval_min_minutes=int_min,
            interval_max_minutes=int_max,
            default_hashtags=self.hashtags_var.get().strip(),
            move_scheduled_videos=self.move_videos_var.get(),
            action_delay_range=(d_min, d_max),
            step_delay_range=(d_min, d_max),
            keep_browser_open=self.keep_open_var.get(),
            tracker=self.tracker,
            on_tracker_updated=lambda: self.ui_queue.put(("refresh_table", None)),
            on_progress=lambda msg: self.ui_queue.put(("log", msg)),
            stop_event=self.stop_event,
            soft_stop_event=self.soft_stop_event,
            force_delete_event=self.force_delete_event,
            on_mumu_ready=self._on_mumu_ready,
            on_proxy_relay_ready=self._on_proxy_relay_ready,
        )

        def _worker():
            try:
                if self._has_open_temp_resources():
                    self.ui_queue.put(("log", "🧹 Dọn dẹp máy ảo MuMuPlayer tạm từ lần dừng tạm thời trước khi chạy lô mới..."))
                    self._cleanup_active_resources()
                report = run_batch_pipeline(**kwargs)
                self.ui_queue.put(
                    (
                        "batch_done",
                        f"🎉 Hoàn thành lô chạy MuMuPlayer! Tổng: {report.total} | Thành công: {report.succeeded} | Lỗi: {report.failed} | Report: {self.tracker.report_excel_path}",
                    )
                )
            except Exception as err:
                self.ui_queue.put(("batch_error", str(err)))

        self.worker_thread = threading.Thread(target=_worker, name="MuMuBatchWorker", daemon=True)
        self.worker_thread.start()

    def request_soft_stop(self) -> None:
        self.force_delete_event.clear()
        self.soft_stop_event.set()
        self.stop_event.set()
        self._append_ui_log(
            "⏸ Đã chọn Dừng tạm thời — dừng thao tác tự động nhưng GIỮ NGUYÊN MuMuPlayer hiện tại mở để bạn tự thao tác/chỉnh sửa. "
            "Khi xong hãy bấm '⏹ Dừng hẳn & Xóa MuMu' để đóng và xóa máy ảo."
        )

    def request_hard_stop(self) -> None:
        self.soft_stop_event.clear()
        self.force_delete_event.set()
        self.stop_event.set()
        self.btn_pause_stop.configure(state="disabled")
        self.btn_hard_stop.configure(state="disabled")
        self._append_ui_log(
            "⏹ Đã chọn Dừng hẳn & Xóa MuMu — đang dừng toàn bộ thao tác, đóng Local Proxy Relay và XÓA máy ảo MuMuPlayer tạm đang mở..."
        )

        def _hard_stop_worker():
            worker = self.worker_thread
            if worker is not None and worker.is_alive():
                worker.join(timeout=4.0)
            self._cleanup_active_resources()
            self.ui_queue.put(("hard_stop_done", "⏹ Đã dừng hẳn, đóng Local Proxy Relay và xóa sạch máy ảo MuMuPlayer tạm."))

        threading.Thread(target=_hard_stop_worker, name="MuMuHardStop", daemon=True).start()

    def reopen_selected_account(self) -> None:
        vm_idx = self._selected_vm_index()

        def _open_worker():
            try:
                ctrl = MuMuController()
                serial, vm_name = ctrl.ensure_vm_running(vm_idx, on_progress=lambda m: self.ui_queue.put(("log", m)))
                self.ui_queue.put(("log", f"Đã mở Template MuMuPlayer #{vm_idx} ({vm_name} | ADB {serial})."))
            except Exception as err:
                self.ui_queue.put(("log", f"❌ Không mở được MuMuPlayer #{vm_idx}: {err}"))

        threading.Thread(target=_open_worker, daemon=True).start()

    def open_excel_report(self) -> None:
        if not self.tracker.report_excel_path.exists():
            self.tracker.export_report()
        if os.name == "nt" and self.tracker.report_excel_path.exists():
            os.startfile(str(self.tracker.report_excel_path))

    def open_excel_tracker(self) -> None:
        if not self.tracker.excel_path.exists():
            self.tracker._export_excel()
        if os.name == "nt" and self.tracker.excel_path.exists():
            os.startfile(str(self.tracker.excel_path))

    def _poll_ui_queue(self) -> None:
        while not self.ui_queue.empty():
            kind, payload = self.ui_queue.get_nowait()
            if kind == "log":
                self._append_ui_log(str(payload))
            elif kind == "mumu_vms":
                labels = list(payload or [])
                if labels and hasattr(self, "vm_combo"):
                    self.vm_combo.configure(values=labels)
                    cur_idx = self._selected_vm_index()
                    matched = next((lbl for lbl in labels if lbl.startswith(f"#{cur_idx} ")), labels[0])
                    self.template_vm_var.set(matched)
            elif kind == "refresh_table":
                self._refresh_tracker_table()
                self._update_folder_counts()
            elif kind == "refresh_stop_buttons":
                self._refresh_stop_buttons()
            elif kind == "hard_stop_done":
                self._set_running_ui(bool(self.worker_thread is not None and self.worker_thread.is_alive()))
                self._refresh_tracker_table()
                self._update_folder_counts()
                self._append_ui_log(str(payload))
            elif kind == "batch_done":
                self._set_running_ui(False)
                self._refresh_tracker_table()
                self._update_folder_counts()
                self._append_ui_log(str(payload))
            elif kind == "batch_error":
                self._set_running_ui(False)
                self._refresh_tracker_table()
                self._append_ui_log(f"❌ Lỗi dừng batch: {payload}")
                messagebox.showerror("Lỗi chạy Autopost MuMuPlayer", str(payload), parent=self.root)
        self.root.after(200, self._poll_ui_queue)

    def _on_close(self) -> None:
        running = bool(self.worker_thread is not None and self.worker_thread.is_alive())
        has_temp = self._has_open_temp_resources()
        if running or has_temp:
            prompt = (
                "Luồng MuMuPlayer đang chạy. Bạn có muốn dừng hẳn và xóa máy ảo tạm đang mở?"
                if running
                else "Đang có máy ảo MuMuPlayer tạm mở từ lần Dừng tạm thời. Bạn có muốn đóng và xóa trước khi thoát?"
            )
            if not messagebox.askyesno(
                "Xác nhận đóng & dọn dẹp MuMuPlayer",
                prompt,
                parent=self.root,
            ):
                return
            self.soft_stop_event.clear()
            self.force_delete_event.set()
            self.stop_event.set()
            if running and self.worker_thread is not None:
                self.worker_thread.join(timeout=3.0)
            self._cleanup_active_resources()
        for sess in self.manual_sessions:
            try:
                sess.close()
            except Exception:
                pass
        self._save_settings(silent=True)
        self.root.destroy()
