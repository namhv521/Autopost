"""Autopost desktop UI and its single-worker dispatch loop."""
import queue
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from selenium.common.exceptions import WebDriverException

from autopost.platforms import LoginRequired, Unconfirmed
from autopost.scheduling.queue import display_time, schedule_time, video_file

STATUSES = {
    "waiting": "Đang chờ", "running": "Đang xử lý", "posted": "TikTok đã nhận",
    "failed": "Lỗi", "unknown": "Cần đối chiếu", "cancelled": "Đã hủy",
}
BG, INK, MUTED, ACCENT = "#f2f6f5", "#132d29", "#485f59", "#08695b"


class App:
    def __init__(self, root, posts, publisher, close_browser):
        self.root, self.posts, self.publisher = root, posts, publisher
        self.close_browser = close_browser
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.progress = queue.SimpleQueue()
        self.future = None
        self.action = ""
        self.post_id = None
        self.editing = None
        self.paused = False
        self.closing = False
        self.video = tk.StringVar()
        self.when = tk.StringVar()
        self.mode = tk.StringVar(value="now")
        self.form_title = tk.StringVar(value="Tạo bài đăng")
        self.notice = tk.StringVar(value="Mở Chrome để đăng nhập TikTok lần đầu.")
        self.feedback = tk.StringVar()
        self.detail = tk.StringVar()
        self.build()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(250, self.tick)

    def build(self):
        root = self.root
        root.title("Autopost TikTok")
        root.geometry("960x660")
        root.minsize(800, 610)
        root.configure(background=BG)
        root.option_add("*Font", "{Segoe UI} 10")
        style = ttk.Style(root)
        style.configure("Surface.TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Hint.TLabel", foreground=MUTED)
        style.configure("Error.TLabel", foreground="#a42132")
        style.configure("Title.TLabel", font=("Segoe UI", 25, "bold"), foreground=INK)
        style.configure("Section.TLabel", font=("Segoe UI", 15, "bold"), foreground=INK)
        style.configure("TButton", padding=(12, 7))
        style.configure("Treeview", rowheight=30)
        style.configure("TRadiobutton", background=BG)
        style.configure("Action.TButton", font=("Segoe UI", 10, "bold"), padding=(14, 7))
        style.map("Action.TButton", foreground=[("!disabled", ACCENT)])

        page = ttk.Frame(root, padding=(26, 20), style="Surface.TFrame")
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(6, weight=1)

        ttk.Label(page, text="Autopost TikTok", style="Title.TLabel").grid(sticky="w")
        session = ttk.Frame(page, style="Surface.TFrame")
        session.grid(sticky="ew", pady=(7, 14))
        session.columnconfigure(0, weight=1)
        ttk.Label(session, textvariable=self.notice, style="Hint.TLabel", wraplength=400).grid(
            row=0, column=0, sticky="w", padx=(0, 10)
        )
        self.browser_buttons = []
        for column, (label, action) in enumerate(
            [("Đăng nhập Chrome", "login"), ("Kiểm tra phiên", "check"), ("Mở Studio", "studio")], 1
        ):
            button = ttk.Button(session, text=label, command=lambda name=action: self.browser_action(name))
            button.grid(row=0, column=column, padx=(5, 0))
            self.browser_buttons.append(button)

        ttk.Separator(page).grid(sticky="ew")
        ttk.Label(page, textvariable=self.form_title, style="Section.TLabel").grid(sticky="w", pady=(12, 6))
        form = ttk.Frame(page, style="Surface.TFrame")
        form.grid(sticky="ew")
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="Video").grid(row=0, column=0, sticky="w", padx=(0, 14))
        ttk.Entry(form, textvariable=self.video).grid(row=0, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(form, text="Chọn tệp", command=self.choose).grid(row=0, column=2, sticky="ew")
        ttk.Label(form, text="Mô tả").grid(row=1, column=0, sticky="nw", pady=(9, 0))
        self.caption = tk.Text(form, height=3, wrap="word", font=("Segoe UI", 10), undo=True,
                               highlightthickness=1, highlightbackground="#9aada8", highlightcolor=ACCENT,
                               padx=6, pady=5)
        self.caption.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(7, 0))

        timing = ttk.Frame(form, style="Surface.TFrame")
        timing.grid(row=2, column=1, columnspan=2, sticky="w", pady=(9, 0))
        for label, mode in [("Đăng ngay", "now"), ("Hẹn giờ", "later")]:
            ttk.Radiobutton(timing, text=label, variable=self.mode, value=mode,
                            command=self.update_form).pack(side="left", padx=(0, 10))
        self.date = ttk.Entry(timing, textvariable=self.when, width=21)
        self.date.pack(side="left", padx=(0, 9))
        ttk.Label(timing, text="DD/MM/YYYY HH:MM · giờ Việt Nam", style="Hint.TLabel").pack(side="left")
        submit = ttk.Frame(form, style="Surface.TFrame")
        submit.grid(row=3, column=1, columnspan=2, sticky="ew", pady=(7, 8))
        self.save_button = ttk.Button(submit, style="Action.TButton", command=self.save)
        self.save_button.pack(side="left")
        self.reset_button = ttk.Button(submit, text="Bỏ chỉnh sửa", command=self.reset)
        self.reset_button.pack(side="left", padx=7)
        ttk.Label(form, textvariable=self.feedback, style="Error.TLabel", wraplength=690).grid(
            row=4, column=1, columnspan=2, sticky="w"
        )

        bar = ttk.Frame(page, style="Surface.TFrame")
        bar.grid(sticky="ew", pady=(13, 6))
        ttk.Label(bar, text="Hàng đợi đăng", style="Section.TLabel").pack(side="left")
        self.cancel_button = ttk.Button(bar, text="Hủy bài chờ", command=self.cancel)
        self.cancel_button.pack(side="right")
        self.edit_button = ttk.Button(bar, text="Sửa / thử lại", command=self.edit)
        self.edit_button.pack(side="right", padx=7)

        listing = ttk.Frame(page)
        listing.grid(sticky="nsew")
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(listing, columns=("video", "due", "status"), show="headings", selectmode="browse")
        for name, label, width, stretch in [
            ("video", "Video", 370, True), ("due", "Giờ đăng dự kiến", 165, False), ("status", "Trạng thái", 155, False),
        ]:
            self.tree.heading(name, text=label, anchor="w")
            self.tree.column(name, width=width, minwidth=110, stretch=stretch)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(listing, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        ttk.Label(page, textvariable=self.detail, style="Hint.TLabel", wraplength=740).grid(sticky="w", pady=(8, 2))
        ttk.Label(page, text="Giữ app chạy và máy thức để đăng đúng giờ. Bài quá hạn sẽ chạy khi app mở lại.",
                  style="Hint.TLabel").grid(sticky="w")
        self.update_form()

    def update_form(self):
        later = self.mode.get() == "later"
        self.date.configure(state="normal" if later else "disabled")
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
            self.feedback.set("")

    def reset(self):
        self.editing = None
        self.form_title.set("Tạo bài đăng")
        self.video.set("")
        self.caption.delete("1.0", "end")
        self.when.set("")
        self.mode.set("now")
        self.feedback.set("")
        self.update_form()

    def save(self):
        try:
            video = video_file(self.video.get())
            now = time.time()
            due = schedule_time(self.when.get(), now) if self.mode.get() == "later" else now
            caption = self.caption.get("1.0", "end-1c").strip()
            post_id = self.posts.save(self.editing, video, caption, due)
        except (OSError, ValueError) as exc:
            self.feedback.set(str(exc))
            return
        self.reset()
        self.refresh(post_id)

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
        self.caption.delete("1.0", "end")
        self.caption.insert("1.0", row["caption"])
        self.mode.set("later" if row["due"] > time.time() else "now")
        self.when.set(display_time(row["due"]) if self.mode.get() == "later" else "")
        self.feedback.set("")
        self.update_form()

    def cancel(self):
        row = self.selected()
        if row and self.posts.transition(row["id"], "waiting", "cancelled"):
            if self.editing == row["id"]:
                self.reset()
            self.refresh(row["id"])

    def refresh(self, select=None):
        selection = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for row in self.posts.list():
            self.tree.insert("", "end", iid=str(row["id"]), values=(
                Path(row["video"]).name, display_time(row["due"]), STATUSES[row["status"]],
            ))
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
        for button in self.browser_buttons:
            button.configure(state="disabled")
        self.future = self.worker.submit(function, *args)

    def browser_action(self, action):
        if self.future is not None:
            return
        if action in {"login", "check"}:
            self.paused = True
        self.notice.set("Đang mở Chrome…" if action != "check" else "Đang kiểm tra TikTok Studio…")
        self.submit(action, {"login": self.publisher.open_login, "check": self.publisher.check_login,
                             "studio": self.publisher.open_studio}[action])

    def finish(self):
        future, action = self.future, self.action
        self.future = None
        status, detail = "posted", "TikTok Studio đã phản hồi sau khi gửi bài."
        try:
            future.result()
        except LoginRequired as exc:
            self.paused = True
            status, detail = "waiting", str(exc)
        except Unconfirmed as exc:
            status, detail = "unknown", str(exc)
        except WebDriverException as exc:
            status, detail = "failed", f"Lỗi Chrome. Kiểm tra cửa sổ Chrome và thử lại. {exc.msg.splitlines()[0] if exc.msg else ''}"
        except Exception as exc:
            status, detail = "failed", str(exc)

        if action == "publish":
            self.posts.transition(self.post_id, "running", status, detail)
            self.refresh(self.post_id)
            self.notice.set(detail)
        elif status != "posted":
            self.notice.set(detail)
        elif action == "login":
            self.notice.set("Đăng nhập trong Chrome, rồi bấm Kiểm tra phiên để tiếp tục hàng đợi.")
        elif action == "check":
            self.paused = False
            self.notice.set("Phiên TikTok đã sẵn sàng.")
        else:
            self.notice.set("Đã mở danh sách nội dung trong TikTok Studio.")

        for button in self.browser_buttons:
            button.configure(state="normal")

    def tick(self):
        while not self.progress.empty():
            self.notice.set(self.progress.get_nowait())
        if self.future is not None and self.future.done():
            if self.closing:
                self.worker.shutdown(wait=False)
                self.root.destroy()
                return
            self.finish()
        if self.future is None and not self.paused:
            row = self.posts.claim(time.time(), self.editing)
            if row is not None:
                self.post_id = row["id"]
                self.refresh(self.post_id)
                self.notice.set("Đang mở trang tải video…")
                self.submit("publish", self.publisher.publish, Path(row["video"]), row["caption"],
                            self.progress.put)
        self.root.after(400, self.tick)

    def close(self):
        if self.closing:
            return
        if self.future is not None:
            messagebox.showinfo("Autopost TikTok", "Chờ thao tác Chrome hiện tại kết thúc trước khi đóng app.",
                                parent=self.root)
            return
        self.closing = True
        self.notice.set("Đang đóng Chrome…")
        self.submit("close", self.close_browser)
