"""Wire up the desktop application and its persistent data."""
import msvcrt
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from autopost.browser.chrome import BrowserProfiles
from autopost.platforms.tiktok import TikTok
from autopost.scheduling.queue import PostQueue
from autopost.ui.desktop import App

DATA = Path(os.environ["LOCALAPPDATA"]) / "AutopostTikTok"


def main():
    root = tk.Tk()
    root.withdraw()
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / "app.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            messagebox.showinfo("Autopost TikTok", "Ứng dụng đã chạy trong một cửa sổ khác.", parent=root)
            root.destroy()
            return
        posts = PostQueue(DATA / "posts.sqlite3")
        try:
            browsers = BrowserProfiles(DATA)
            App(root, posts, lambda account_id, key: TikTok(browsers.for_account(account_id, key)),
                browsers.close, DATA / "queued-videos")
            root.deiconify()
            root.mainloop()
        finally:
            posts.db.close()
