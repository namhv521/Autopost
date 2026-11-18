"""Autopost desktop UI and its single-worker dispatch loop."""
import csv
import queue
import sqlite3
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from selenium.common.exceptions import NoSuchDriverException, SessionNotCreatedException, WebDriverException

from autopost.platforms import LoginRequired, Unconfirmed
from autopost.platforms.credentials import read_credentials, save_credentials
from autopost.scheduling.folder_batch import import_folder
from autopost.scheduling.queue import display_time, schedule_time, video_file
from autopost.ui.accounts_page import AccountsPage
from autopost.ui.theme import ACCENT, BORDER, ERROR, FIELD, MUTED, SELECTED, TEXT, WARNING, apply_theme
from autopost.platforms.analytics import format_compact, format_int

STATUSES = {
    "waiting": "Đang chờ", "running": "Đang xử lý", "posted": "TikTok đã nhận",
    "failed": "Lỗi", "unknown": "Cần đối chiếu", "cancelled": "Đã hủy",
}
PLATFORMS = ("TikTok", "Fanpage", "YouTube", "Instagram", "Threads")


class CredentialsDialog(simpledialog.Dialog):
    def body(self, master):
        self.username = ttk.Entry(master, width=34)
        self.password = ttk.Entry(master, width=34, show="*")
        for row, (label, field) in enumerate([("Email / tên đăng nhập", self.username), ("Mật khẩu", self.password)]):
            ttk.Label(master, text=label).grid(row=row, column=0, sticky="w", padx=5, pady=5)
            field.grid(row=row, column=1, padx=5, pady=5)
        ttk.Label(master, text="Để trống cả hai ô để xóa thông tin đã lưu.").grid(row=2, columnspan=2)
        return self.username

    def validate(self):
        if bool(self.username.get().strip()) != bool(self.password.get()):
            messagebox.showinfo("Thông tin đăng nhập", "Nhập đủ cả hai ô hoặc để trống cả hai.", parent=self)
            return False
        return True

    def apply(self):
        self.result = self.username.get().strip(), self.password.get()


class App:
    def __init__(self, root, posts, publisher_for, close_browser, media_dir):
        self.root, self.posts, self.publisher_for = root, posts, publisher_for
        self.account_id = None
        self.action_account = None
        self.login_account = None
        self.close_browser = close_browser
        self.media_dir = media_dir.resolve()
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.progress = queue.SimpleQueue()
        self.future = None
        self.action = ""
        self.post_id = None
        self.editing = None
        self.closing = False
        self.release_when_idle = False
        self.video = tk.StringVar()
        self.filename = tk.StringVar(value="Chưa chọn video")
        self.when = tk.StringVar()
        self.mode = tk.StringVar(value="now")
        self.form_title = tk.StringVar(value="Tạo bài đăng")
        self.notice = tk.StringVar(value="Chọn tài khoản và bấm Start để chạy lịch.")
        self.account_label = tk.StringVar()
        self.feedback = tk.StringVar()
        self.detail = tk.StringVar()
        self.folder = tk.StringVar()
        self.batch_start = tk.StringVar(value=display_time(time.time() + 3600))
        self.batch_min = tk.StringVar(value="10")
        self.batch_max = tk.StringVar(value="15")
        self.batch_feedback = tk.StringVar()
        self.analytics_total = tk.StringVar(value="—")
        self.analytics_period = tk.StringVar(value="")
        self.analytics_delta = tk.StringVar(value="—")
        self.analytics_video_count = tk.StringVar(value="0")
        self.analytics_daily_count = tk.StringVar(value="0")
        self.analytics_note = tk.StringVar(value="Chưa quét số liệu. Bấm Quét số liệu để đọc từ TikTok Studio.")
        self.build()
        self.update_account_label()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(250, self.tick)

    def build(self):
        root = self.root
        root.title("Autopost")
        root.geometry("1040x670")
        root.minsize(900, 630)
        apply_theme(root)

        shell = ttk.Frame(root)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(0, weight=1)
        sidebar = ttk.Frame(shell, style="Sidebar.TFrame", padding=(12, 18))
        sidebar.grid(row=0, column=0, sticky="ns")
        ttk.Label(sidebar, text="Autopost", style="Brand.TLabel").pack(anchor="w", padx=8)
        ttk.Label(sidebar, text="Studio đăng bài · TikTok", style="BrandSub.TLabel").pack(anchor="w", padx=8, pady=(0, 16))
        ttk.Label(sidebar, text="NỀN TẢNG", style="SidebarSection.TLabel").pack(anchor="w", padx=8, pady=(0, 8))
        self.platform = tk.StringVar(value="TikTok")
        for name in PLATFORMS:
            icon = {"TikTok": "🎵", "Fanpage": "📘", "YouTube": "▶️",
                    "Instagram": "📸", "Threads": "🧵"}.get(name, "●")
            ttk.Radiobutton(sidebar, text=f"{icon}  {name}", variable=self.platform, value=name,
                            style="Nav.TRadiobutton", command=self.show_platform).pack(fill="x", pady=2)
        ttk.Label(sidebar, text="\nMẹo\nGiữ app mở để đăng đúng giờ.\nTừng tài khoản dùng một profile Chrome riêng.",
                  style="SidebarTip.TLabel").pack(anchor="w", side="bottom", padx=8, pady=(0, 6))

        content = ttk.Frame(shell, padding=(18, 16))
        content.grid(row=0, column=1, sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.accounts_page = AccountsPage(content, self)
        self.schedule_page = page = ttk.Frame(content)
        self.unavailable_page = ttk.Frame(content, style="Panel.TFrame", padding=20)
        self.unavailable_title = tk.StringVar()
        ttk.Label(self.unavailable_page, textvariable=self.unavailable_title,
                  style="Section.TLabel").pack(anchor="w")
        ttk.Label(self.unavailable_page, text="Tích hợp tài khoản và lịch đăng đang chờ triển khai.",
                  style="Hint.TLabel").pack(anchor="w", pady=(8, 0))
        status_label = ttk.Label(content, textvariable=self.notice, foreground=MUTED)
        status_label.grid(row=1, column=0, sticky="ew", pady=(9, 0))
        content.bind("<Configure>", lambda event: status_label.configure(wraplength=max(200, event.width - 36)))

        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        header = ttk.Frame(page, style="Card.TFrame", padding=(18, 14))
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="Bảng điều khiển đăng bài", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.account_label, style="Pill.TLabel").grid(row=0, column=1, sticky="e", padx=(12, 0))
        ttk.Button(header, text="Đổi tài khoản", command=self.open_accounts).grid(row=0, column=2, padx=(10, 0))
        ttk.Label(header, text="Chọn tài khoản, tạo bài rồi bấm Start. Theo dõi tiến độ trong Hàng đợi.",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.tabs = ttk.Notebook(page)
        self.tabs.grid(sticky="nsew")
        self.tabs.enable_traversal()
        form = ttk.Frame(self.tabs, padding=(20, 14), style="Panel.TFrame")
        listing = ttk.Frame(self.tabs, padding=(20, 14), style="Panel.TFrame")
        self.tabs.add(form, text="Tạo bài")
        self.tabs.add(listing, text="Hàng đợi")
        self.build_batch()
        self.build_analytics()
        form.columnconfigure(0, weight=1)

        ttk.Label(form, textvariable=self.form_title, style="Section.TLabel").grid(sticky="w", pady=(0, 10))
        ttk.Label(form, text="Video", style="Field.TLabel").grid(sticky="w")
        file_row = ttk.Frame(form, style="Panel.TFrame")
        file_row.grid(sticky="ew", pady=(4, 9))
        file_row.columnconfigure(1, weight=1)
        self.choose_button = ttk.Button(file_row, text="Chọn video…", command=self.choose)
        self.choose_button.grid(row=0, column=0, padx=(0, 10))
        ttk.Entry(file_row, textvariable=self.filename, state="readonly").grid(row=0, column=1, sticky="ew")
        ttk.Label(form, text="Mô tả và hashtag (tùy chọn)", style="Field.TLabel").grid(sticky="w")
        self.caption = tk.Text(form, height=3, wrap="word", font=("Segoe UI", 10), undo=True,
                               background=FIELD, foreground=TEXT, insertbackground=TEXT,
                               selectbackground=SELECTED, selectforeground=TEXT, relief="flat",
                               highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                               padx=9, pady=7)
        self.caption.grid(sticky="ew", pady=(4, 8))

        timing = ttk.Frame(form, style="Panel.TFrame")
        timing.grid(sticky="ew")
        ttk.Label(timing, text="Thời điểm đăng", style="Field.TLabel").pack(side="left", padx=(0, 14))
        for label, mode in [("Đăng ngay", "now"), ("Hẹn giờ", "later")]:
            ttk.Radiobutton(timing, text=label, variable=self.mode, value=mode,
                            command=self.update_form).pack(side="left", padx=(0, 13))
        self.date_row = ttk.Frame(form, style="Panel.TFrame")
        self.date_row.grid(sticky="ew", pady=(4, 0))
        ttk.Label(self.date_row, text="Ngày và giờ", style="Panel.TLabel").pack(side="left", padx=(0, 8))
        self.date = ttk.Entry(self.date_row, textvariable=self.when, width=21)
        self.date.pack(side="left", padx=(0, 9))
        ttk.Label(self.date_row, text="DD/MM/YYYY HH:MM · giờ Việt Nam", style="Hint.TLabel").pack(side="left")
        submit = ttk.Frame(form, style="Panel.TFrame")
        submit.grid(sticky="ew", pady=(9, 3))
        self.save_button = ttk.Button(submit, style="Action.TButton", command=self.save)
        self.save_button.pack(side="left")
        self.reset_button = ttk.Button(submit, text="Bỏ chỉnh sửa", command=self.reset)
        self.reset_button.pack(side="left", padx=7)
        ttk.Label(form, textvariable=self.feedback, style="Error.TLabel", wraplength=620).grid(sticky="w")

        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(1, weight=1)
        bar = ttk.Frame(listing, style="Panel.TFrame")
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Label(bar, text="Hàng đợi đăng", style="Section.TLabel").pack(side="left")
        self.cancel_button = ttk.Button(bar, text="Hủy lịch", style="Danger.TButton", command=self.cancel)
        self.cancel_button.pack(side="right")
        self.edit_button = ttk.Button(bar, text="Sửa / thử lại", command=self.edit)
        self.edit_button.pack(side="right", padx=7)
        self.tree = ttk.Treeview(listing, columns=("video", "due", "status"), show="headings", selectmode="browse")
        for name, label, width, stretch in [
            ("video", "Video", 300, True), ("due", "Giờ đăng · Việt Nam", 155, False),
            ("status", "Trạng thái", 135, False),
        ]:
            self.tree.heading(name, text=label, anchor="w")
            self.tree.column(name, width=width, minwidth=110, stretch=stretch)
        self.tree.grid(row=1, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        for status, color in {"running": ACCENT, "posted": ACCENT, "failed": ERROR,
                              "unknown": WARNING, "cancelled": MUTED}.items():
            self.tree.tag_configure(status, foreground=color)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        self.tree.bind("<Return>", lambda _: self.edit())
        self.tree.bind("<Double-1>", lambda event: self.edit() if self.tree.identify_row(event.y) else None)
        detail = ttk.Label(listing, textvariable=self.detail, style="Hint.TLabel")
        detail.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        listing.bind("<Configure>", lambda event: detail.configure(wraplength=max(200, event.width - 40)))

        ttk.Label(page, text="Giữ app mở và máy thức để đăng đúng giờ. Chrome sẽ tự mở khi cần.",
                  foreground=MUTED).grid(sticky="w", pady=(9, 0))
        self.update_form()
        self.open_accounts()

    def show_page(self, page):
        for frame in (self.accounts_page, self.schedule_page, self.unavailable_page):
            if frame is not page:
                frame.grid_remove()
        page.grid(row=0, column=0, sticky="nsew")

    def show_platform(self):
        platform = self.platform.get()
        if platform == "TikTok":
            self.open_accounts()
        else:
            self.unavailable_title.set(f"Quản lý {platform}")
            self.show_page(self.unavailable_page)

    def update_account_label(self):
        self.account_rows = {row["id"]: row for row in self.posts.accounts()}
        account = self.account_rows.get(self.account_id)
        if account is None or account["archived"]:
            account = next((row for row in self.account_rows.values() if not row["archived"]), None)
        self.account_id = account["id"] if account else None
        if account:
            state = "Đang chạy lịch" if account["enabled"] else "Đã dừng"
            self.account_label.set(f'{account["name"]} · {state}')
        else:
            self.account_label.set("Chưa có tài khoản TikTok")
        self.accounts_page.refresh()
        self.refresh_analytics()

    def open_accounts(self):
        self.platform.set("TikTok")
        self.show_page(self.accounts_page)

    def open_schedule(self, tab):
        if not self.activate_selected():
            return
        self.show_page(self.schedule_page)
        self.tabs.select(tab)

    def activate_selected(self):
        row = self.account_rows.get(self.accounts_page.selected_id())
        if row is None or row["archived"]:
            return False
        if row["id"] == self.account_id:
            return True
        if (self.editing or self.video.get() or self.caption.get("1.0", "end-1c").strip()) and not messagebox.askyesno(
            "Đổi tài khoản", "Bỏ thay đổi chưa lưu và chuyển tài khoản?", parent=self.root
        ):
            return False
        self.reset()
        self.folder.set("")
        self.batch_feedback.set("")
        self.account_id = row["id"]
        self.update_account_label()
        self.refresh()
        return True

    def add_account(self):
        name = simpledialog.askstring("Thêm tài khoản TikTok", "Tên để nhận biết tài khoản", parent=self.root)
        if name is None or not name.strip():
            return
        try:
            account_id = self.posts.add_account(name.strip())
        except sqlite3.IntegrityError:
            self.notice.set("Tên này đã có. Nếu tài khoản đã xóa, có thể hiện lại và khôi phục.")
            return
        self.update_account_label()
        self.accounts_page.refresh(account_id)
        self.notice.set("Đã thêm tài khoản. Bấm Start để mở profile và kiểm tra đăng nhập.")

    def archive_selected(self):
        if self.future is not None:
            return
        row = self.account_rows.get(self.accounts_page.selected_id())
        if row is None:
            return
        account_id = row["id"]
        if row["archived"]:
            self.posts.archive_account(account_id, False)
            self.update_account_label()
            self.accounts_page.refresh(account_id)
            self.notice.set("Đã khôi phục tài khoản. Bấm Start để tiếp tục lịch.")
            return
        if not messagebox.askyesno(
            "Xóa tài khoản khỏi Autopost",
            f'Dừng lịch và ẩn tài khoản {row["name"]}? Bạn có thể khôi phục lịch và profile sau.',
            parent=self.root,
        ):
            return
        self.posts.archive_account(account_id, True)
        if self.account_id == account_id:
            self.reset()
            self.folder.set("")
            self.batch_feedback.set("")
            self.account_id = None
        self.update_account_label()
        self.refresh()
        self.notice.set("Đã xóa khỏi danh sách và dừng lịch của tài khoản.")
        if self.login_account == account_id:
            self.login_account = None
            self.submit("archive_release", self.close_browser)

    def credential_key(self, account_id):
        return self.account_rows[account_id]["credential_key"]

    def edit_credentials(self):
        if not self.activate_selected():
            return
        account_id = self.account_id
        dialog = CredentialsDialog(self.root, title="Thông tin tự đăng nhập")
        if dialog.result is None:
            return
        try:
            save_credentials(self.credential_key(account_id), *dialog.result)
        except Exception:
            self.notice.set("Không lưu được thông tin vào Windows Credential Manager.")
            return
        self.notice.set("Đã cập nhật thông tin tự đăng nhập của tài khoản.")

    def build_batch(self):
        panel = ttk.Frame(self.tabs, padding=(20, 14), style="Panel.TFrame")
        self.tabs.add(panel, text="Lên lịch thư mục")
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text="Lên lịch cho cả thư mục", style="Section.TLabel").grid(sticky="w", pady=(0, 10))
        folder_row = ttk.Frame(panel, style="Panel.TFrame")
        folder_row.grid(sticky="ew", pady=(0, 10))
        folder_row.columnconfigure(1, weight=1)
        ttk.Button(folder_row, text="Chọn thư mục…", command=self.choose_folder).grid(row=0, column=0, padx=(0, 10))
        ttk.Entry(folder_row, textvariable=self.folder, state="readonly").grid(row=0, column=1, sticky="ew")

        fields = ttk.Frame(panel, style="Panel.TFrame")
        fields.grid(sticky="w")
        ttk.Label(fields, text="Bài đầu tiên", style="Field.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Entry(fields, textvariable=self.batch_start, width=21).grid(row=0, column=1, columnspan=3, sticky="w")
        ttk.Label(fields, text="DD/MM/YYYY HH:MM · giờ Việt Nam", style="Hint.TLabel").grid(row=0, column=4, sticky="w")
        ttk.Label(fields, text="Khoảng cách giữa bài", style="Field.TLabel").grid(row=1, column=0, sticky="w", pady=10)
        ttk.Entry(fields, textvariable=self.batch_min, width=6).grid(row=1, column=1, sticky="w")
        ttk.Label(fields, text="đến", style="Hint.TLabel").grid(row=1, column=2, padx=8)
        ttk.Entry(fields, textvariable=self.batch_max, width=6).grid(row=1, column=3, sticky="w")
        ttk.Label(fields, text="giờ, chọn ngẫu nhiên", style="Hint.TLabel").grid(row=1, column=4, sticky="w", padx=(8, 0))
        ttk.Label(panel, text="Video được xếp theo tên, ví dụ 1, 2, 10. Lịch tự chuyển sang ngày tiếp theo.",
                  style="Hint.TLabel", wraplength=625).grid(sticky="w", pady=(4, 5))
        ttk.Label(panel, text="Tệp gốc sẽ bị xóa sau khi app sao chép video và lưu lịch thành công.",
                  style="Hint.TLabel", wraplength=625).grid(sticky="w")
        self.batch_button = ttk.Button(panel, text="Lên lịch và xóa tệp gốc", style="Action.TButton", command=self.save_batch)
        self.batch_button.grid(sticky="w", pady=(12, 6))
        ttk.Label(panel, textvariable=self.batch_feedback, style="Hint.TLabel", wraplength=625).grid(sticky="w")

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self.root, title="Chọn thư mục video", mustexist=True)
        if path:
            self.folder.set(path)
            self.batch_feedback.set("")

    def save_batch(self):
        if self.future is not None or self.account_id is None:
            return
        try:
            minimum, maximum = int(self.batch_min.get()), int(self.batch_max.get())
        except ValueError:
            self.batch_feedback.set("Nhập khoảng cách bằng số giờ nguyên.")
            return
        try:
            if not self.folder.get():
                raise ValueError("Chọn thư mục video trước.")
            first = schedule_time(self.batch_start.get(), time.time())
            if not 1 <= minimum <= maximum <= 8760:
                raise ValueError("Nhập số giờ nguyên từ 1 đến 8760. Khoảng thấp phải nhỏ hơn hoặc bằng khoảng cao.")
        except ValueError as exc:
            self.batch_feedback.set(str(exc))
            return
        self.batch_feedback.set("Đang sao chép video và lưu lịch…")
        self.save_button.configure(state="disabled")
        self.submit("batch", import_folder, self.posts.path, self.media_dir,
                    Path(self.folder.get()).resolve(), first, minimum, maximum, self.progress.put, self.account_id)

    def build_analytics(self):
        panel = ttk.Frame(self.tabs, padding=(20, 14), style="Panel.TFrame")
        self.tabs.add(panel, text="Lượt xem")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(3, weight=1)

        header = ttk.Frame(panel, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="Hiệu suất kênh", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        actions = ttk.Frame(header, style="Panel.TFrame")
        actions.grid(row=0, column=1, sticky="e")
        self.analytics_open = ttk.Button(actions, text="Mở TikTok Analytics", command=self.open_analytics_page)
        self.analytics_open.pack(side="left", padx=(0, 6))
        self.analytics_scan = ttk.Button(actions, text="Quét số liệu", style="Action.TButton", command=self.scan_analytics)
        self.analytics_scan.pack(side="left", padx=(0, 6))
        self.analytics_export = ttk.Button(actions, text="Xuất CSV…", command=self.export_analytics)
        self.analytics_export.pack(side="left")

        stats = ttk.Frame(panel, style="Panel.TFrame")
        stats.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        cards = [
            (self.analytics_total, "Lượt xem kênh", "Số liệu do TikTok Studio cung cấp"),
            (self.analytics_delta, "Tăng so với lần trước", "Chênh lệch giữa hai lần quét"),
            (self.analytics_video_count, "Video đã đồng bộ", "Lượt xem từng video"),
        ]
        for column, (value, label, hint) in enumerate(cards):
            card = ttk.Frame(stats, style="Card.TFrame", padding=(16, 12))
            card.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 10, 0))
            stats.columnconfigure(column, weight=1)
            ttk.Label(card, textvariable=value, style="CardValue.TLabel").pack(anchor="w")
            ttk.Label(card, text=label, style="CardTitle.TLabel").pack(anchor="w", pady=(2, 0))
            ttk.Label(card, text=hint, style="CardHint.TLabel").pack(anchor="w", pady=(2, 0))
        lower = ttk.Frame(panel, style="Panel.TFrame")
        lower.grid(row=2, column=0, sticky="nsew")
        lower.columnconfigure(0, weight=1)
        lower.columnconfigure(1, weight=1)
        lower.rowconfigure(0, weight=1)

        daily = ttk.Frame(lower, style="Panel.TFrame")
        daily.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        daily.columnconfigure(0, weight=1)
        daily.rowconfigure(1, weight=1)
        ttk.Label(daily, text="Theo ngày", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.analytics_daily_tree = ttk.Treeview(daily, columns=("day", "views"), show="headings", selectmode="browse")
        self.analytics_daily_tree.heading("day", text="Ngày", anchor="w")
        self.analytics_daily_tree.heading("views", text="Lượt xem", anchor="w")
        self.analytics_daily_tree.column("day", width=150, minwidth=110, stretch=True)
        self.analytics_daily_tree.column("views", width=110, minwidth=90, stretch=False)
        self.analytics_daily_tree.grid(row=1, column=0, sticky="nsew")
        daily_scroll = ttk.Scrollbar(daily, orient="vertical", command=self.analytics_daily_tree.yview)
        daily_scroll.grid(row=1, column=1, sticky="ns")
        self.analytics_daily_tree.configure(yscrollcommand=daily_scroll.set)

        videos = ttk.Frame(lower, style="Panel.TFrame")
        videos.grid(row=0, column=1, sticky="nsew")
        videos.columnconfigure(0, weight=1)
        videos.rowconfigure(1, weight=1)
        ttk.Label(videos, text="Theo video", style="CardTitle.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.analytics_video_tree = ttk.Treeview(videos, columns=("title", "views", "published"), show="headings", selectmode="browse")
        self.analytics_video_tree.heading("title", text="Video", anchor="w")
        self.analytics_video_tree.heading("views", text="Lượt xem", anchor="w")
        self.analytics_video_tree.heading("published", text="Ngày đăng", anchor="w")
        self.analytics_video_tree.column("title", width=200, minwidth=120, stretch=True)
        self.analytics_video_tree.column("views", width=90, minwidth=80, stretch=False)
        self.analytics_video_tree.column("published", width=110, minwidth=90, stretch=False)
        self.analytics_video_tree.grid(row=1, column=0, sticky="nsew")
        video_scroll = ttk.Scrollbar(videos, orient="vertical", command=self.analytics_video_tree.yview)
        video_scroll.grid(row=1, column=1, sticky="ns")
        self.analytics_video_tree.configure(yscrollcommand=video_scroll.set)

        ttk.Label(panel, textvariable=self.analytics_note, style="Hint.TLabel",
                  wraplength=940).grid(row=3, column=0, sticky="w", pady=(10, 0))
    def refresh_analytics(self):
        if not hasattr(self, "analytics_daily_tree"):
            return
        self.analytics_daily_tree.delete(*self.analytics_daily_tree.get_children())
        self.analytics_video_tree.delete(*self.analytics_video_tree.get_children())
        if self.account_id is None:
            self.analytics_total.set("—")
            self.analytics_delta.set("—")
            self.analytics_period.set("")
            self.analytics_video_count.set("0")
            self.analytics_daily_count.set("0")
            return
        snapshots = self.posts.analytics_snapshots(self.account_id)
        latest = snapshots[0] if snapshots else None
        previous = snapshots[1] if len(snapshots) > 1 else None
        if latest is not None and latest["total_views"] is not None:
            self.analytics_total.set(format_compact(latest["total_views"]))
            self.analytics_period.set(latest["period"] or "")
            delta = None
            if previous is not None and previous["total_views"] is not None:
                delta = latest["total_views"] - previous["total_views"]
            if delta is None:
                self.analytics_delta.set("—")
            elif delta >= 0:
                self.analytics_delta.set("+" + format_int(delta))
            else:
                self.analytics_delta.set(format_int(delta))
        else:
            self.analytics_total.set("—")
            self.analytics_delta.set("—")
            self.analytics_period.set("")
        daily = self.posts.analytics_daily(self.account_id)
        self.analytics_daily_count.set(str(len(daily)))
        for row in daily:
            self.analytics_daily_tree.insert("", "end", values=(row["day"], format_int(row["views"])))
        videos = self.posts.analytics_videos(self.account_id)
        self.analytics_video_count.set(str(len(videos)))
        for row in videos:
            self.analytics_video_tree.insert("", "end", values=(row["title"], format_int(row["views"]), row["published"]))
    def scan_analytics(self):
        if self.future is not None or not self.activate_selected():
            return
        if self.login_account not in {None, self.account_id}:
            self.notice.set("Hãy hoàn tất đăng nhập hoặc đóng Chrome của tài khoản đang mở trước.")
            return
        self.action_account = self.account_id
        self.notice.set("Đang mở TikTok Analytics…")
        self.submit("analytics", self.collect_analytics, self.account_id, self.credential_key(self.account_id))

    def open_analytics_page(self):
        if self.future is not None or not self.activate_selected():
            return
        if self.login_account not in {None, self.account_id}:
            self.notice.set("Hãy hoàn tất đăng nhập hoặc đóng Chrome của tài khoản đang mở trước.")
            return
        self.action_account = self.account_id
        self.submit("analytics_open", self.collect_analytics_open, self.account_id, self.credential_key(self.account_id))

    def collect_analytics(self, account_id, credential_key):
        return self.publisher_for(account_id, credential_key).analytics(self.progress.put)

    def collect_analytics_open(self, account_id, credential_key):
        self.publisher_for(account_id, credential_key).open_analytics()

    def export_analytics(self):
        if self.account_id is None:
            return
        daily = self.posts.analytics_daily(self.account_id)
        videos = self.posts.analytics_videos(self.account_id)
        snapshots = self.posts.analytics_snapshots(self.account_id)
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Xuất số liệu", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")], initialfile="autopost-luot-xem.csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Loại", "Ngày / Video", "Lượt xem", "Ghi chú"])
            for row in daily:
                writer.writerow(["Theo ngày", row["day"], row["views"], ""])
            for row in videos:
                writer.writerow(["Theo video", row["title"], row["views"], row["published"]])
            for row in snapshots:
                when = time.strftime("%d/%m/%Y %H:%M", time.localtime(row["captured_at"]))
                writer.writerow(["Lần quét", when, row["total_views"], row["period"] or row["note"] or ""])
        self.notice.set(f"Đã xuất số liệu ra {path}.")

    def update_form(self):
        later = self.mode.get() == "later"
        if later:
            self.date_row.grid()
        else:
            self.date_row.grid_remove()
        if later and not self.when.get():
            self.when.set(display_time(time.time() + 3600))
        self.save_button.configure(text="Lưu thay đổi" if self.editing else "Lưu lịch" if later else "Đăng video")
        self.reset_button.configure(state="normal" if self.editing else "disabled")

    def choose(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Chọn video", filetypes=[("Video", "*.mp4 *.mov *.avi *.mkv *.webm")]
        )
        if path:
            self.video.set(path)
            self.filename.set(Path(path).name)
            self.feedback.set("")

    def reset(self):
        self.editing = None
        self.form_title.set("Tạo bài đăng")
        self.video.set("")
        self.filename.set("Chưa chọn video")
        self.caption.delete("1.0", "end")
        self.when.set("")
        self.mode.set("now")
        self.feedback.set("")
        self.update_form()

    def save(self):
        if self.account_id is None or (self.future is not None and self.action == "batch"):
            return
        try:
            video = video_file(self.video.get())
            now = time.time()
            due = schedule_time(self.when.get(), now) if self.mode.get() == "later" else now
            caption = self.caption.get("1.0", "end-1c").strip()
            post_id = self.posts.save(self.editing, video, caption, due, self.account_id)
        except (OSError, ValueError) as exc:
            self.feedback.set(str(exc))
            return
        self.reset()
        self.update_account_label()
        self.refresh(post_id)
        self.tabs.select(1)
        self.tree.focus_set()

    def selected(self):
        items = self.tree.selection()
        return self.posts.get(int(items[0])) if items else None

    def edit(self):
        row = self.selected()
        if not row or row["status"] not in {"waiting", "failed"}:
            return
        self.editing = row["id"]
        self.form_title.set("Chỉnh sửa bài đăng")
        self.video.set(row["video"])
        self.filename.set(Path(row["video"]).name)
        self.caption.delete("1.0", "end")
        self.caption.insert("1.0", row["caption"])
        self.mode.set("later" if row["due"] > time.time() else "now")
        self.when.set(display_time(row["due"]) if self.mode.get() == "later" else "")
        self.feedback.set("")
        self.update_form()
        self.tabs.select(0)
        self.choose_button.focus_set()

    def cancel(self):
        row = self.selected()
        if row and self.posts.transition(row["id"], "waiting", "cancelled"):
            if self.editing == row["id"]:
                self.reset()
            self.update_account_label()
            self.refresh(row["id"])

    def refresh(self, select=None):
        selection = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for row in self.posts.list(self.account_id):
            self.tree.insert("", "end", iid=str(row["id"]), values=(
                Path(row["video"]).name, display_time(row["due"]), STATUSES[row["status"]],
            ), tags=(row["status"],))
        target = str(select) if select is not None else selection[0] if selection else None
        if target and self.tree.exists(target):
            self.tree.selection_set(target)
            self.tree.see(target)
        self.show_detail()

    def show_detail(self):
        row = self.selected()
        status = row["status"] if row else None
        self.edit_button.configure(state="normal" if status in {"waiting", "failed"} else "disabled")
        self.cancel_button.configure(state="normal" if status == "waiting" else "disabled")
        if row:
            self.detail.set(row["detail"] or f'{STATUSES[status]} · {row["video"]}')
        elif self.tree.get_children():
            self.detail.set("Chọn một bài để xem chi tiết.")
        else:
            self.detail.set("Hàng đợi trống. Chọn video ở trên để tạo bài đầu tiên.")

    def submit(self, action, function, *args):
        self.action = action
        self.batch_button.configure(state="disabled")
        self.future = self.worker.submit(function, *args)
        self.accounts_page.update_buttons()

    def run_account_action(self, account_id, action, credential_key):
        publisher = self.publisher_for(account_id, credential_key)
        if action == "login":
            publisher.open_login()
        elif action == "studio":
            publisher.open_studio()
        elif action == "analytics_open":
            publisher.open_analytics()
        elif action == "analytics":
            return publisher.analytics(self.progress.put)
        else:
            try:
                publisher.check_login()
            except LoginRequired:
                credentials = read_credentials(credential_key)
                if credentials is None:
                    publisher.open_login()
                    return False
                try:
                    publisher.login_with_password(*credentials)
                except LoginRequired as exc:
                    return str(exc)
            return True

    def browser_action(self, action):
        if self.future is not None:
            return
        if action != "release" and not self.activate_selected():
            return
        if action not in {"release", "stop"} and self.login_account not in {None, self.account_id}:
            self.notice.set("Hãy hoàn tất đăng nhập hoặc đóng Chrome của tài khoản đang mở trước.")
            return
        self.action_account = self.account_id
        self.release_when_idle = False
        if action == "stop":
            self.posts.enable_account(self.account_id, False)
            self.update_account_label()
            self.notice.set("Đã dừng lịch của tài khoản đang chọn.")
            if self.login_account == self.account_id:
                self.login_account = None
                self.submit("release", self.close_browser)
            return
        if action == "release":
            self.login_account = None
            self.notice.set("Đang đóng Chrome…")
            self.submit(action, self.close_browser)
            return
        self.notice.set("Đang mở Chrome và kiểm tra phiên…" if action == "start" else "Đang mở Chrome…")
        self.submit(action, self.run_account_action, self.account_id, action, self.credential_key(self.account_id))

    def finish(self):
        future, action = self.future, self.action
        self.future = None
        self.batch_button.configure(state="normal")
        self.accounts_page.update_buttons()
        if action == "batch":
            self.finish_batch(future)
            return
        account_id = self.action_account
        result = None
        status, detail = "posted", "TikTok Studio đã phản hồi sau khi gửi bài."
        try:
            result = future.result()
        except LoginRequired as exc:
            self.posts.enable_account(account_id, False)
            status, detail = "waiting", str(exc)
        except Unconfirmed as exc:
            status, detail = "unknown", str(exc)
        except (NoSuchDriverException, SessionNotCreatedException) as exc:
            self.posts.enable_account(account_id, False)
            lines = (exc.msg or str(exc)).strip().splitlines()
            status, detail = "waiting", f"Không mở được Chrome. {lines[0] if lines else ''}"
        except WebDriverException as exc:
            status = "failed"
            lines = (exc.msg or str(exc)).strip().splitlines()
            detail = f"Lỗi Chrome. {lines[0] if lines else 'Không mở được phiên.'}"
        except Exception as exc:
            status, detail = "failed", str(exc)

        if action == "analytics":
            if isinstance(result, dict):
                self.posts.save_analytics(
                    account_id, result.get("total_views"), result.get("period") or "",
                    result.get("daily") or [], result.get("videos") or [], result.get("note") or "")
                self.notice.set("Đã cập nhật số liệu lượt xem.")
            else:
                self.notice.set(detail)
            self.tabs.select(3)
            self.refresh_analytics()
            self.update_account_label()
            return

        if action == "analytics_open":
            self.notice.set("Đã mở TikTok Analytics trong Chrome. Hãy chọn khoảng thời gian rồi bấm Quét số liệu.")
            self.update_account_label()
            return

        if action == "publish":
            self.release_when_idle = status == "posted"
            self.posts.transition(self.post_id, "running", status, detail)
            if status == "posted":
                self.remove_posted_copy(self.post_id)
            self.refresh(self.post_id)
            self.notice.set(detail)
        elif status != "posted":
            self.notice.set(detail)
        elif action == "login" or (action == "start" and result is not True):
            self.posts.enable_account(account_id, False)
            self.login_account = account_id
            self.notice.set(result or "Đăng nhập vào đúng tài khoản trong Chrome, rồi bấm Start lần nữa.")
        elif action == "start":
            self.login_account = None
            self.posts.enable_account(account_id, True)
            self.release_when_idle = True
            self.notice.set("Phiên TikTok đã sẵn sàng. Đang chạy lịch của tài khoản.")
        elif action == "release":
            self.notice.set("Chrome đã đóng.")
        elif action in {"idle_release", "archive_release"}:
            self.notice.set(self.notice.get() + " Chrome đã đóng.")
        else:
            self.notice.set("Đã mở danh sách nội dung trong TikTok Studio.")
        self.update_account_label()

    def publish(self, account_id, credential_key, video, caption):
        publisher = self.publisher_for(account_id, credential_key)
        try:
            publisher.publish(video, caption, self.progress.put)
        except LoginRequired:
            credentials = read_credentials(credential_key)
            if credentials is None:
                raise
            self.progress.put("Phiên TikTok đã hết hạn. Đang đăng nhập lại…")
            publisher.login_with_password(*credentials)
            publisher.publish(video, caption, self.progress.put)

    def finish_batch(self, future):
        self.save_button.configure(state="normal")
        try:
            first, count, removed, skipped, error = future.result()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.batch_feedback.set(str(exc))
            self.notice.set("Chưa tạo được lịch thư mục.")
            return
        message = f"Đã lên lịch {count} bài. Đã xóa {removed} tệp gốc. Bỏ qua {skipped} tệp."
        self.batch_feedback.set(f"{message} {error}".strip())
        self.notice.set(message)
        self.update_account_label()
        self.refresh(first)
        if count and not error:
            self.tabs.select(1)

    def remove_posted_copy(self, post_id):
        row = self.posts.get(post_id)
        if row["status"] != "posted":
            return
        path = Path(row["video"])
        if path.parent.parent != self.media_dir or self.posts.active_video(str(path), excluding=post_id):
            return
        try:
            path.unlink(missing_ok=True)
            path.parent.rmdir()
        except OSError:
            pass

    def tick(self):
        while not self.progress.empty():
            self.notice.set(self.progress.get_nowait())
        if self.future is not None and self.future.done():
            if self.closing:
                self.worker.shutdown(wait=False)
                self.root.destroy()
                return
            self.finish()
        if self.future is None and self.login_account is None:
            row = self.posts.claim(time.time(), self.editing)
            if row is not None:
                self.post_id = row["id"]
                self.action_account = row["account_id"]
                self.update_account_label()
                self.refresh(self.post_id)
                self.notice.set("Đang mở trang tải video…")
                self.submit("publish", self.publish, row["account_id"], self.credential_key(row["account_id"]),
                            Path(row["video"]), row["caption"])
            elif self.release_when_idle:
                self.release_when_idle = False
                self.submit("idle_release", self.close_browser)
        self.root.after(300 if self.future is not None else 1000, self.tick)

    def close(self):
        if self.closing:
            return
        if self.future is not None:
            messagebox.showinfo("Autopost TikTok", "Chờ thao tác hiện tại kết thúc trước khi đóng app.",
                                parent=self.root)
            return
        self.closing = True
        self.notice.set("Đang đóng Chrome…")
        self.submit("close", self.close_browser)
