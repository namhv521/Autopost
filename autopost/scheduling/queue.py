"""Persistent local queue for TikTok posts."""
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

VIETNAM = timezone(timedelta(hours=7))
DATE_FORMAT = "%d/%m/%Y %H:%M"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}


def display_time(timestamp):
    return datetime.fromtimestamp(timestamp, VIETNAM).strftime(DATE_FORMAT)


def schedule_time(value, now):
    try:
        timestamp = datetime.strptime(value.strip(), DATE_FORMAT).replace(tzinfo=VIETNAM).timestamp()
    except (ValueError, OverflowError) as exc:
        raise ValueError("Nhập ngày giờ theo mẫu DD/MM/YYYY HH:MM.") from exc
    if timestamp <= now:
        raise ValueError("Ngày giờ đăng phải ở tương lai.")
    return timestamp


def video_file(value):
    path = Path(value.strip()).expanduser().resolve()
    if path.suffix.lower() not in VIDEO_EXTENSIONS or not path.is_file() or not path.stat().st_size:
        raise ValueError("Chọn một tệp video có nội dung và còn tồn tại.")
    return str(path)


class PostQueue:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY,
                    video TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    due REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'waiting',
                    detail TEXT NOT NULL DEFAULT ''
                )
            """)
            self.db.execute("""
                UPDATE posts SET status='unknown', detail=?
                WHERE status='running'
            """, ("App dừng khi đang xử lý. Kiểm tra TikTok Studio trước khi tạo lại bài.",))

    def list(self):
        return self.db.execute("""
            SELECT * FROM posts
            ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END,
                     CASE WHEN status='waiting' THEN due ELSE -id END, id
        """).fetchall()

    def get(self, post_id):
        return self.db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()

    def save(self, post_id, video, caption, due):
        with self.db:
            if post_id is None:
                return self.db.execute(
                    "INSERT INTO posts (video, caption, due) VALUES (?, ?, ?)",
                    (video, caption, due),
                ).lastrowid
            updated = self.db.execute("""
                UPDATE posts SET video=?, caption=?, due=?, status='waiting', detail=''
                WHERE id=? AND status IN ('waiting', 'failed')
            """, (video, caption, due, post_id))
            if not updated.rowcount:
                raise ValueError("Bài này không còn có thể sửa.")
            return post_id

    def transition(self, post_id, previous, status, detail=""):
        with self.db:
            return self.db.execute("""
                UPDATE posts SET status=?, detail=? WHERE id=? AND status=?
            """, (status, detail, post_id, previous)).rowcount == 1

    def claim(self, now, editing=None):
        row = self.db.execute("""
            SELECT * FROM posts WHERE status='waiting' AND due<=? AND id IS NOT ?
            ORDER BY due, id LIMIT 1
        """, (now, editing)).fetchone()
        if row and self.transition(row["id"], "waiting", "running"):
            return row
        return None
