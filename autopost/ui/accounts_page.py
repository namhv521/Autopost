"""TikTok account management page."""
import tkinter as tk
from tkinter import ttk

from autopost.scheduling.queue import display_time
from autopost.ui.theme import ACCENT, MUTED


class AccountsPage(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Panel.TFrame", padding=20)
        self.app = app
        self.show_archived = tk.BooleanVar(value=False)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        header = ttk.Frame(self, style="Panel.TFrame")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ttk.Label(header, text="Tài khoản TikTok", style="Section.TLabel").pack(side="left")
        self.add_button = ttk.Button(header, text="Thêm tài khoản", style="Action.TButton", command=app.add_account)
        self.add_button.pack(side="right")

        table = ttk.Frame(self, style="Panel.TFrame")
        table.grid(row=1, column=0, sticky="nsew")
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("name", "status", "count", "next"),
                                 show="headings", selectmode="browse")
        for key, title, width, stretch in [
            ("name", "Tài khoản", 200, True), ("status", "Trạng thái", 120, False),
            ("count", "Bài chờ", 76, False), ("next", "Lịch gần nhất", 140, False),
        ]:
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, minwidth=width if not stretch else 110, stretch=stretch)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.tag_configure("active", foreground=ACCENT)
        self.tree.tag_configure("archived", foreground=MUTED)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.update_buttons())
        self.tree.bind("<Double-1>", self.open_selected)
        self.tree.bind("<Return>", lambda _: app.open_schedule(1))
        self.empty = ttk.Label(table, text="Chưa có tài khoản. Bấm Thêm tài khoản để bắt đầu.", style="Hint.TLabel")

        ttk.Checkbutton(self, text="Hiện tài khoản đã xóa", variable=self.show_archived,
                        style="Panel.TCheckbutton", command=self.refresh).grid(row=2, column=0, sticky="w", pady=(7, 0))
        primary = ttk.Frame(self, style="Panel.TFrame")
        primary.grid(row=3, column=0, sticky="ew", pady=(9, 0))
        secondary = ttk.Frame(self, style="Panel.TFrame")
        secondary.grid(row=4, column=0, sticky="ew", pady=(6, 0))
        self.buttons = {}
        for row, actions in [
            (primary, [("create", "Tạo bài", lambda: app.open_schedule(0)),
                       ("schedule", "Xem lịch đăng", lambda: app.open_schedule(1)),
                       ("plan", "Lên lịch thư mục", lambda: app.open_schedule(2)),
                       ("start", "Start", lambda: app.browser_action("start")),
                       ("stop", "Dừng", lambda: app.browser_action("stop"))]),
            (secondary, [("login", "Đăng nhập", lambda: app.browser_action("login")),
                         ("credentials", "Tự đăng nhập…", app.edit_credentials),
                         ("views", "Lượt xem", lambda: app.open_schedule(3)),
                         ("studio", "Mở Studio", lambda: app.browser_action("studio")),
                         ("release", "Đóng Chrome", lambda: app.browser_action("release")),
                         ("delete", "Xóa tài khoản", app.archive_selected)]),
        ]:
            for key, text, command in actions:
                button = ttk.Button(row, text=text, command=command)
                button.pack(side="left", padx=(0, 6))
                self.buttons[key] = button

    def selected_id(self):
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def open_selected(self, event):
        if self.tree.identify_row(event.y) and self.buttons["schedule"].instate(["!disabled"]):
            self.app.open_schedule(1)

    def refresh(self, select=None):
        if select is None:
            select = self.selected_id() or self.app.account_id
        rows = [row for row in self.app.account_rows.values() if self.show_archived.get() or not row["archived"]]
        existing = set(self.tree.get_children())
        for index, row in enumerate(rows):
            item = str(row["id"])
            status = "Đã xóa" if row["archived"] else "Đang chạy" if row["enabled"] else "Đã dừng"
            due = display_time(row["next_due"]) if row["next_due"] is not None else ""
            values = (row["name"], status, row["waiting_count"], due)
            tags = ("archived",) if row["archived"] else ("active",) if row["enabled"] else ()
            if item in existing:
                existing.remove(item)
                self.tree.item(item, values=values, tags=tags)
            else:
                self.tree.insert("", index, iid=item, values=values, tags=tags)
        self.tree.delete(*existing)
        if select is not None and self.tree.exists(str(select)):
            if select != self.selected_id():
                self.tree.selection_set(str(select))
                self.tree.see(str(select))
        elif self.tree.get_children():
            self.tree.selection_set(self.tree.get_children()[0])
        if self.tree.get_children():
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.45, anchor="center")
        self.update_buttons()

    def update_buttons(self):
        account = self.app.account_rows.get(self.selected_id())
        ready = self.app.future is None
        active = account is not None and not account["archived"]
        self.add_button.configure(state="normal" if ready else "disabled")
        archived = account is not None and account["archived"]
        self.buttons["delete"].configure(text="Khôi phục" if archived else "Xóa tài khoản",
                                         style="TButton" if archived else "Danger.TButton")
        for key, button in self.buttons.items():
            if key == "release":
                enabled = ready
            elif key == "delete":
                enabled = ready and account is not None
            elif key in {"create", "schedule", "plan", "views"}:
                enabled = active
            else:
                enabled = ready and active
            button.configure(state="normal" if enabled else "disabled")
