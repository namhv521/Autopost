"""Persistent local queue for TikTok posts."""
import hashlib
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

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
    def __init__(self, path, *, recover=True):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY,
                    platform TEXT NOT NULL DEFAULT 'tiktok',
                    name TEXT NOT NULL COLLATE NOCASE,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    credential_key TEXT,
                    UNIQUE(platform, name)
                )
            """)
            if "credential_key" not in {column["name"] for column in self.db.execute("PRAGMA table_info(accounts)")}:
                self.db.execute("ALTER TABLE accounts ADD COLUMN credential_key TEXT")
            if "archived" not in {column["name"] for column in self.db.execute("PRAGMA table_info(accounts)")}:
                self.db.execute("ALTER TABLE accounts ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
            self.db.execute("INSERT OR IGNORE INTO accounts (id, name) VALUES (1, 'TikTok mặc định')")
            for row in self.db.execute("SELECT id FROM accounts WHERE credential_key IS NULL").fetchall():
                self.db.execute("UPDATE accounts SET credential_key=? WHERE id=?", (uuid4().hex, row["id"]))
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
                CREATE TABLE IF NOT EXISTS imported_videos (
                    source_key TEXT PRIMARY KEY,
                    post_id INTEGER NOT NULL REFERENCES posts(id)
                )
            """)
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS analytics_snapshots (
                    id INTEGER PRIMARY KEY,
                    account_id INTEGER NOT NULL,
                    captured_at REAL NOT NULL,
                    total_views INTEGER,
                    period TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'tiktok'
                )
            """)
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS analytics_daily (
                    account_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    views INTEGER NOT NULL,
                    captured_at REAL NOT NULL,
                    PRIMARY KEY(account_id, day)
                )
            """)
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS analytics_videos (
                    account_id INTEGER NOT NULL,
                    video_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    views INTEGER NOT NULL,
                    published TEXT NOT NULL DEFAULT '',
                    captured_at REAL NOT NULL,
                    PRIMARY KEY(account_id, video_key)
                )
            """)
            if "account_id" not in {column["name"] for column in self.db.execute("PRAGMA table_info(posts)")}:
                self.db.execute("ALTER TABLE posts ADD COLUMN account_id INTEGER NOT NULL DEFAULT 1")
            if recover:
                self.db.execute("""
                    UPDATE posts SET status='unknown', detail=?
                    WHERE status='running'
                """, ("App dừng khi đang xử lý. Kiểm tra TikTok Studio trước khi tạo lại bài.",))

    def already_imported(self, source_key):
        return self.db.execute(
            "SELECT 1 FROM imported_videos WHERE source_key=?", (source_key,)
        ).fetchone() is not None

    def active_video(self, video, excluding=None):
        return self.db.execute("""
            SELECT 1 FROM posts
            WHERE video = ? COLLATE NOCASE AND id IS NOT ? AND status IN ('waiting', 'running', 'failed', 'unknown')
        """, (video, excluding)).fetchone() is not None

    def accounts(self):
        return self.db.execute("""
            SELECT accounts.*, COUNT(posts.id) AS waiting_count, MIN(posts.due) AS next_due
            FROM accounts
            LEFT JOIN posts ON posts.account_id=accounts.id AND posts.status='waiting'
            WHERE accounts.platform='tiktok'
            GROUP BY accounts.id ORDER BY accounts.id
        """).fetchall()

    def add_account(self, name):
        with self.db:
            return self.db.execute(
                "INSERT INTO accounts (name, credential_key) VALUES (?, ?)", (name, uuid4().hex)
            ).lastrowid

    def enable_account(self, account_id, enabled):
        with self.db:
            self.db.execute("UPDATE accounts SET enabled=? WHERE id=? AND archived=0", (enabled, account_id))

    def archive_account(self, account_id, archived):
        with self.db:
            self.db.execute("UPDATE accounts SET archived=?, enabled=0 WHERE id=?", (archived, account_id))

    def save_import(self, source_key, video, due, account_id=1):
        with self.db:
            post_id = self.db.execute(
                "INSERT INTO posts (video, caption, due, account_id) VALUES (?, '', ?, ?)",
                (str(video), due, account_id),
            ).lastrowid
            self.db.execute(
                "INSERT INTO imported_videos (source_key, post_id) VALUES (?, ?)", (source_key, post_id)
            )
        return post_id

    def list(self, account_id=1):
        return self.db.execute("""
            SELECT * FROM posts WHERE account_id=?
            ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'waiting' THEN 1 ELSE 2 END,
                     CASE WHEN status='waiting' THEN due ELSE -id END, id
        """, (account_id,)).fetchall()

    def get(self, post_id):
        return self.db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()

    def save(self, post_id, video, caption, due, account_id=1):
        with self.db:
            if post_id is None:
                return self.db.execute(
                    "INSERT INTO posts (video, caption, due, account_id) VALUES (?, ?, ?, ?)",
                    (video, caption, due, account_id),
                ).lastrowid
            updated = self.db.execute("""
                UPDATE posts SET video=?, caption=?, due=?, status='waiting', detail=''
                WHERE id=? AND account_id=? AND status IN ('waiting', 'failed')
            """, (video, caption, due, post_id, account_id))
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
            SELECT posts.* FROM posts JOIN accounts ON accounts.id=posts.account_id
            WHERE accounts.enabled=1 AND accounts.archived=0 AND status='waiting' AND due<=? AND posts.id IS NOT ?
            ORDER BY due, posts.id LIMIT 1
        """, (now, editing)).fetchone()
        if row and self.transition(row["id"], "waiting", "running"):
            return row
        return None

    def save_analytics(self, account_id, total_views, period="", daily=(), videos=(), note="", captured_at=None):
        now = captured_at if captured_at is not None else time.time()
        with self.db:
            self.db.execute("""
                INSERT INTO analytics_snapshots (account_id, captured_at, total_views, period, note)
                VALUES (?, ?, ?, ?, ?)
            """, (account_id, now, total_views, period, note))
            for item in daily or []:
                self.db.execute("""
                    INSERT INTO analytics_daily (account_id, day, views, captured_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(account_id, day) DO UPDATE
                        SET views=excluded.views, captured_at=excluded.captured_at
                """, (account_id, item.get("day") or "", item.get("views") or 0, now))
            for item in videos or []:
                title = (item.get("title") or "").strip()
                if not title:
                    continue
                key = hashlib.sha1((title + "|" + (item.get("published") or "")).encode("utf-8")).hexdigest()
                self.db.execute("""
                    INSERT INTO analytics_videos (account_id, video_key, title, views, published, captured_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(account_id, video_key) DO UPDATE
                        SET title=excluded.title, views=excluded.views, published=excluded.published,
                            captured_at=excluded.captured_at
                """, (account_id, key, title, item.get("views") or 0, item.get("published") or "", now))
        return now

    def analytics_snapshots(self, account_id, limit=60):
        return self.db.execute("""
            SELECT * FROM analytics_snapshots WHERE account_id=? ORDER BY captured_at DESC LIMIT ?
        """, (account_id, limit)).fetchall()

    def analytics_daily(self, account_id, limit=90):
        return self.db.execute("""
            SELECT * FROM analytics_daily WHERE account_id=? ORDER BY day DESC LIMIT ?
        """, (account_id, limit)).fetchall()

    def analytics_videos(self, account_id, limit=300):
        return self.db.execute("""
            SELECT * FROM analytics_videos WHERE account_id=? ORDER BY views DESC LIMIT ?
        """, (account_id, limit)).fetchall()

    def analytics_latest(self, account_id):
        return self.db.execute("""
            SELECT * FROM analytics_snapshots WHERE account_id=? ORDER BY captured_at DESC LIMIT 1
        """, (account_id,)).fetchone()