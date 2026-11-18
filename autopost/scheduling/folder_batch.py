"""Import videos in filename order and safely transfer them into the queue."""
import os
import re
import shutil
import sqlite3
from contextlib import closing, suppress
from random import randint
from uuid import uuid4

from autopost.scheduling.queue import PostQueue, VIDEO_EXTENSIONS


def natural_name(path):
    return tuple(int(part) if i % 2 else part for i, part in enumerate(
        re.split(r"([0-9]+)", path.name.casefold())
    ))


def signature(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def import_folder(db_path, media_dir, folder, due, minimum, maximum, progress, account_id=1):
    if folder == media_dir or media_dir in folder.parents:
        raise ValueError("Chọn thư mục video bên ngoài kho tệp của Autopost.")
    files = sorted(
        (path for path in folder.iterdir() if path.suffix.lower() in VIDEO_EXTENSIONS
         and not path.is_symlink() and path.is_file()),
        key=lambda path: (natural_name(path), path.name.casefold(), path.name),
    )
    if not files:
        raise ValueError("Thư mục không có video hỗ trợ.")
    count = removed = skipped = 0
    first_id = None
    error = ""
    media_dir.mkdir(parents=True, exist_ok=True)
    posts = PostQueue(db_path, recover=False)
    with closing(posts.db):
        for index, source in enumerate(files, 1):
            progress(f"Đang nhập video {index}/{len(files)}…")
            try:
                original = signature(source)
                if not original[2]:
                    skipped += 1
                    continue
                key = repr((os.path.normcase(str(source)), original))
                if posts.already_imported(key) or posts.active_video(str(source)):
                    skipped += 1
                    continue
                slot = media_dir / uuid4().hex
                slot.mkdir()
                staged = slot / source.name
                try:
                    with source.open("rb") as src, staged.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                        dst.flush()
                        os.fsync(dst.fileno())
                    if signature(source) != original or staged.stat().st_size != original[2]:
                        raise OSError("Tệp đã thay đổi khi đang sao chép.")
                    post_id = posts.save_import(key, staged, due, account_id)
                except Exception:
                    with suppress(OSError):
                        staged.unlink(missing_ok=True)
                        slot.rmdir()
                    raise
                count += 1
                if first_id is None:
                    first_id = post_id
                due += randint(minimum * 60, maximum * 60) * 60
                if signature(source) == original:
                    source.unlink()
                    removed += 1
                else:
                    skipped += 1
            except (OSError, ValueError, sqlite3.Error) as exc:
                error = f"Dừng ở {source.name}. {exc}"
                break
    return first_id, count, removed, skipped, error
