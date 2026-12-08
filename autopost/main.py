"""Khởi chạy ứng dụng Desktop Autopost TikTok trên nhân Chrome ShardX."""

from __future__ import annotations

import msvcrt
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from autopost.ui.shardx_app import ShardXAutopostApp

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = WORKSPACE_ROOT / "data"


def main() -> None:
    root = tk.Tk()
    root.withdraw()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (DATA_DIR / "app.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            messagebox.showinfo(
                "Autopost TikTok (ShardX)",
                "Ứng dụng đang mở trong một cửa sổ khác.",
                parent=root,
            )
            root.destroy()
            return

        ShardXAutopostApp(root, WORKSPACE_ROOT)
        root.deiconify()
        root.mainloop()
