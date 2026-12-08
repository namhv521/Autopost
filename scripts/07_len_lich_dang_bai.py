"""Hành động 07: Đẩy video ngẫu nhiên vào MuMuPlayer và lên lịch đăng bài trên app TikTok Studio."""

from __future__ import annotations

from calendar import month_abbr, month_name
from datetime import date, datetime, timedelta
import importlib
from io import BytesIO
from pathlib import Path
import random
import re
import shutil
from subprocess import TimeoutExpired
import time

from PIL import Image

from autopost.browser.mumu_engine import all_nodes_text, find_all_nodes, find_node, parse_bounds
from scripts.context import (
    ActionContext,
    AutopostStepError,
    capture_step_screenshot,
    list_videos_in_folder,
    pick_random_videos_in_folder,
)

ACTION_NAME = "07_len_lich_dang_bai"

_login_mod = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")
_dismiss_common_popups = _login_mod._dismiss_common_popups

_step05_mod = importlib.import_module("scripts.05_vao_profile_doi_avatar")
get_screen_size = _step05_mod.get_screen_size

_GALLERY = re.compile(r"^(?:recents|gần\s*đây)$", re.I)
_UPLOAD = re.compile(r"^(?:upload|tải\s*lên|upload\s+video|tải\s*video\s*lên)$", re.I)
_GALLERY_NEXT = re.compile(r"^(?:next|tiếp(?:\s*theo)?)\s*\(1\)$", re.I)
_EDITOR_NEXT = re.compile(r"^(?:next|tiếp(?:\s*theo)?)$", re.I)
_SCHEDULE = re.compile(r"^(?:schedule(?:\s+post)?|lên\s*lịch(?:\s*đăng)?|hẹn\s*giờ)(?:$|[,\s:])", re.I)
_DONE = re.compile(r"^(?:done|xong|hoàn\s*tất)$", re.I)
_POST = re.compile(r"^(?:post|đăng)$", re.I)
_CAPTION = re.compile(r"describe|caption|description|mô\s*tả", re.I)
_MORE_OPTIONS = re.compile(r"^(?:more\s+options|tùy\s+chọn\s+khác)$", re.I)


def round_up_to_5_minutes(dt: datetime) -> datetime:
    """Làm tròn lên mốc 5 phút gần nhất (chuẩn cột phút 00, 05, ..., 55)."""
    clean = dt.replace(second=0, microsecond=0)
    rem = clean.minute % 5
    if rem != 0:
        clean += timedelta(minutes=(5 - rem))
    return clean


def compute_schedule_slots(
    count: int,
    *,
    start_time: datetime | None = None,
    min_interval_minutes: int = 25,
    max_interval_minutes: int = 40,
    now: datetime | None = None,
    rng: random.Random | None = None,
) -> list[datetime]:
    """Tạo danh sách mốc giờ hẹn đăng hợp lệ (>= hiện tại + 25 phút, bội số 5 phút)."""
    if count <= 0:
        return []
    r = rng or random
    ref_now = now or datetime.now()
    earliest = round_up_to_5_minutes(ref_now + timedelta(minutes=25))
    if start_time is not None and start_time > earliest:
        current = round_up_to_5_minutes(start_time)
    else:
        current = earliest

    low = max(5, int(min_interval_minutes))
    high = max(low, int(max_interval_minutes))

    slots: list[datetime] = []
    for i in range(count):
        if i > 0:
            gap = r.randint(low, high)
            current = round_up_to_5_minutes(current + timedelta(minutes=gap))
        slots.append(current)
    return slots


def build_video_caption(
    video_path: Path,
    *,
    captions_file: Path | None = None,
    default_hashtags: str = "#fyp #xuhuong",
    rng: random.Random | None = None,
) -> str:
    """Tạo nội dung mô tả + hashtag cho video đăng lên TikTok Studio."""
    base_caption, tags = split_caption_and_hashtags(
        captions_file=captions_file,
        default_hashtags=default_hashtags,
        rng=rng,
    )
    if base_caption and tags:
        return f"{base_caption} {tags}".strip()
    if base_caption:
        return base_caption
    return tags


def split_caption_and_hashtags(
    *,
    captions_file: Path | None = None,
    default_hashtags: str = "#fyp #xuhuong",
    rng: random.Random | None = None,
) -> tuple[str, str]:
    """Tách mô tả, tiêu đề và hashtag để nhập riêng theo từng thao tác."""
    r = rng or random
    base_caption = ""
    if captions_file is not None and Path(captions_file).is_file():
        try:
            lines = [
                ln.strip()
                for ln in Path(captions_file).read_text(encoding="utf-8-sig").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            if lines:
                base_caption = r.choice(lines)
        except OSError:
            base_caption = ""
    tags = (default_hashtags or "").strip()
    return base_caption, tags


def _archive_scheduled_video(video_path: Path) -> None:
    """Di chuyển video đã lên lịch thành công sang thư mục con _scheduled/ để tránh trùng bài."""
    archive_dir = video_path.parent / "_scheduled"
    archive_dir.mkdir(parents=True, exist_ok=True)
    dest = archive_dir / video_path.name
    if dest.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = archive_dir / f"{video_path.stem}_{stamp}{video_path.suffix}"
    shutil.move(str(video_path), str(dest))


def _find_create_upload_node(nodes: list[dict[str, str]]) -> dict[str, str] | None:
    upload_btn = find_node(
        nodes,
        _UPLOAD,
        prefer_topmost=True,
    )
    if upload_btn is not None and "EditText" not in upload_btn.get("cls", ""):
        return upload_btn
    btn = find_node(
        nodes,
        re.compile(r"^(?:create|tạo|new\s*post|bài\s*viết\s*mới|\+)$", re.I),
        prefer_topmost=True,
    )
    if btn is not None and "EditText" not in btn.get("cls", ""):
        return btn
    for n in nodes:
        combined = f"{n.get('id','')} {n.get('desc','')}".lower()
        if any(k in combined for k in ("upload", "create", "publish", "add_post", "btn_post")):
            rect = parse_bounds(n.get("bounds", ""))
            if rect and rect[1] > 180:
                return n
    return None


def _tap_upload_or_create(session, nodes: list[dict[str, str]], button: dict[str, str]) -> bool:
    sw, _ = get_screen_size(nodes, getattr(session, "device_spec", None))
    bounds = parse_bounds(button.get("bounds", ""))
    is_upload = any(_UPLOAD.fullmatch(button.get(key) or "") for key in ("text", "desc"))
    if (
        bounds is not None and is_upload and button.get("clickable") == "false"
        and bounds[2] - bounds[0] < sw * 0.35
    ):
        # Một số bản chỉ hiện nhãn Upload; nút phản hồi ở dấu + bên trái nhãn.
        session.tap(max(0, bounds[0] - round(sw * 0.018)), (bounds[1] + bounds[3]) // 2)
        return True
    return session.tap_node(button)


_VIDEO_EXCLUDE_CTRL_RE = re.compile(
    r"camera|take\s+photo|chụp\s+ảnh|record|quay|close|back|cancel|next|confirm|save|search|setting|manage|delete|trash",
    re.IGNORECASE,
)


def _pick_first_video_thumbnail(
    nodes: list[dict[str, str]],
    screen_w: int = 720,
    screen_h: int = 1280,
) -> dict[str, str] | None:
    min_y1 = int(screen_h * 0.10)
    max_y2 = int(screen_h * 0.92)
    min_w = max(80, int(screen_w * 0.14))
    max_w = max(min_w + 50, int(screen_w * 0.55))
    min_h = max(80, int(screen_w * 0.14))
    max_h = max(min_h + 50, int(screen_h * 0.48))

    for n in nodes:
        if n.get("enabled") == "false":
            continue
        cls = n.get("cls", "")
        if "ImageView" not in cls and "ViewGroup" not in cls and "FrameLayout" not in cls:
            continue
        combined = f"{n.get('text', '')} {n.get('desc', '')} {n.get('id', '')}".strip()
        if combined and _VIDEO_EXCLUDE_CTRL_RE.search(combined):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        x1, y1, x2, y2 = rect
        w, h = x2 - x1, y2 - y1
        if y1 >= min_y1 and y2 <= max_y2 and min_w <= w <= max_w and min_h <= h <= max_h:
            return n
    return None


def _wait_for_node(ctx: ActionContext, session, label: re.Pattern[str], attempts: int = 10):
    for _ in range(attempts):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        node = find_node(nodes, label, prefer_topmost=True)
        if node is not None:
            return nodes, node
        time.sleep(0.7)
    return nodes, None


def _node_center(node: dict[str, str]) -> tuple[int, int] | None:
    bounds = parse_bounds(node.get("bounds", ""))
    if bounds is None:
        return None
    left, top, right, bottom = bounds
    return (left + right) // 2, (top + bottom) // 2


def _wheel_date(label: str, today: date) -> date | None:
    if label.casefold() in {"today", "hôm nay"}:
        return today
    match = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2})", label)
    if not match:
        return None
    month_name_found, day = match.groups()
    for month in range(1, 13):
        if month_name_found.casefold() not in {month_abbr[month].casefold(), month_name[month].casefold()}:
            continue
        dates = []
        for year in (today.year - 1, today.year, today.year + 1):
            try:
                dates.append(date(year, month, int(day)))
            except ValueError:
                continue
        return min(dates, key=lambda value: abs(value - today), default=None)
    return None


def _schedule_wheels(nodes: list[dict[str, str]], sw: int, sh: int, today: date):
    done = find_node(nodes, _DONE, prefer_topmost=True)
    done_center = _node_center(done) if done is not None else None
    if done_center is None or done_center[1] < sh * 0.8:
        return None
    for title in find_all_nodes(nodes, _SCHEDULE):
        center = _node_center(title)
        if center and sw * 0.3 < center[0] < sw * 0.7 and sh * 0.42 < center[1] < done_center[1]:
            break
    else:
        return None

    # Trên sheet, hàng đang chọn nằm khoảng 40% từ tiêu đề tới nút Done.
    middle_y = round(center[1] + (done_center[1] - center[1]) * 0.40)
    columns = [[], [], []]
    for node in nodes:
        point = _node_center(node)
        if point is None or abs(point[1] - middle_y) > (done_center[1] - center[1]) * 0.34:
            continue
        text = (node.get("text") or node.get("desc") or "").strip()
        column = 0 if point[0] < sw * 0.4 else 1 if point[0] < sw * 0.67 else 2
        if column == 0:
            value = _wheel_date(text, today)
        else:
            value = int(text) if re.fullmatch(r"\d{1,2}", text) else None
            if value is not None and value >= (24 if column == 1 else 60):
                value = None
        if value is not None:
            columns[column].append((value, point, node))
    if not all(columns):
        return None
    selected = [min(column, key=lambda entry: abs(entry[1][1] - middle_y)) for column in columns]
    return done, middle_y, selected, columns


def _configured_schedule_matches(nodes: list[dict[str, str]], slot_dt: datetime) -> bool:
    row_nodes = find_all_nodes(nodes, _SCHEDULE)
    hour, minute = slot_dt.hour, slot_dt.minute
    time_pattern = rf"\b0?{hour}:{minute:02d}\b"
    day = slot_dt.day
    month = slot_dt.month
    date_pattern = rf"(?:{month_abbr[month]}\.?|{month_name[month]})\s+0?{day}\b"
    if slot_dt.date() == datetime.now().date():
        date_pattern = rf"(?:{date_pattern}|\btoday\b|hôm\s+nay)"
    for row in row_nodes:
        center = _node_center(row)
        bounds = parse_bounds(row.get("bounds", ""))
        if center is None or bounds is None:
            continue
        labels = []
        for node in nodes:
            point = _node_center(node)
            if point is None or abs(point[1] - center[1]) > max(24, (bounds[3] - bounds[1]) // 2):
                continue
            labels.append(f"{node.get('text', '')} {node.get('desc', '')}")
        row_text = " ".join(labels)
        if re.search(date_pattern, row_text, re.I) and re.search(time_pattern, row_text):
            return True
    return False


def _configure_android_schedule_time(ctx: ActionContext, session, slot_dt: datetime) -> None:
    today = datetime.now().date()
    targets = (slot_dt.date(), slot_dt.hour, slot_dt.minute)
    previous = None
    repeated = 0
    for _ in range(72):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
        wheels = _schedule_wheels(nodes, sw, sh, today)
        if wheels is None:
            if _configured_schedule_matches(nodes, slot_dt):
                return
            time.sleep(0.6)
            repeated += 1
            if repeated == 6:
                break
            continue
        done, middle_y, selected, columns = wheels
        values = tuple(choice[0] for choice in selected)
        if values == targets:
            if not session.tap_node(done):
                break
            ctx.human_pause(f"Đã nhấn Done cho lịch {slot_dt:%d/%m/%Y %H:%M}")
            for _ in range(8):
                ctx.check_cancelled()
                if _configured_schedule_matches(session.dump_nodes(), slot_dt):
                    return
                time.sleep(0.6)
            break
        repeated = repeated + 1 if values == previous else 0
        previous = values
        if repeated >= 3:
            break
        column = next(i for i, value in enumerate(values) if value != targets[i])
        visible = next((entry for entry in columns[column] if entry[0] == targets[column]), None)
        if visible is not None and repeated == 0:
            session.tap(*visible[1])
        else:
            difference = targets[column] - values[column]
            if column == 0:
                difference = difference.days
            else:
                span = (0, 24, 60)[column]
                difference = (difference + span // 2) % span - span // 2
            x = selected[column][1][0]
            distance = min(abs(difference), 3) * max(20, round(sh * 0.046))
            session.swipe(x, middle_y, x, middle_y - (distance if difference > 0 else -distance), duration_ms=460)
        time.sleep(0.65)

    raise AutopostStepError(f"Chưa xác nhận được ngày và giờ lên lịch {slot_dt:%d/%m/%Y %H:%M} trên TikTok Studio.")


def _apply_editor_audio(ctx: ActionContext, session) -> None:
    sound_label = re.compile(r"^(?:add\s+sound|thêm\s+âm\s+thanh)$", re.I)
    for_you = re.compile(r"^(?:for\s+you|dành\s+cho\s+bạn)$", re.I)
    volume_label = re.compile(r"^(?:volume|âm\s+lượng)$", re.I)
    nodes, sound = _wait_for_node(ctx, session, sound_label, attempts=6)
    if sound is None or not session.tap_node(sound):
        raise AutopostStepError("Không mở được Add sound trong màn hình chỉnh video.")
    ctx.human_pause("Đã mở Add sound")

    nodes, recommendation_tab = _wait_for_node(ctx, session, for_you)
    anchor = _node_center(recommendation_tab) if recommendation_tab is not None else None
    if anchor is None or find_node(nodes, volume_label) is None:
        raise AutopostStepError("Không nhận diện được bảng chọn nhạc và nút Volume.")
    if session.tap_node(recommendation_tab):
        ctx.human_pause("Đã chọn danh sách nhạc For You")
    nodes, recommendation_tab = _wait_for_node(ctx, session, for_you, attempts=5)
    anchor = _node_center(recommendation_tab) if recommendation_tab is not None else None
    if anchor is None or find_node(nodes, volume_label) is None:
        raise AutopostStepError("Bảng nhạc For You chưa sẵn sàng.")
    sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
    # Dòng nhạc đầu tiên nằm ngay dưới hàng tab, như lượt thao tác mẫu.
    session.tap(round(sw * 0.40), anchor[1] + round(sh * 0.058))
    ctx.human_pause("Đã chọn bản nhạc đầu tiên trong For You")
    _, volume = _wait_for_node(ctx, session, volume_label)
    if volume is None or not session.tap_node(volume):
        raise AutopostStepError("Không mở được phần chỉnh Volume.")

    nodes, done = _wait_for_node(ctx, session, _DONE)
    original = find_node(nodes, re.compile(r"^(?:original|âm\s+thanh\s+gốc)$", re.I))
    added = find_node(nodes, re.compile(r"^(?:sound|âm\s+thanh)$", re.I))
    if done is None or original is None or added is None:
        raise AutopostStepError("Không nhận diện được hai thanh chỉnh âm lượng.")
    for label, ratio in ((original, 0.57), (added, 0.17)):
        position = _node_center(label)
        if position is None:
            raise AutopostStepError("Không xác định được vị trí thanh âm lượng.")
        session.tap(round(sw * ratio), position[1] + round(sh * 0.053))
        ctx.human_pause("Đã chỉnh âm lượng video")
    if not session.tap_node(done):
        raise AutopostStepError("Không bấm được Done sau khi chỉnh âm lượng.")
    ctx.human_pause("Đã lưu âm lượng")

    nodes = session.dump_nodes()
    if find_node(nodes, for_you) is not None and find_node(nodes, volume_label) is not None:
        session.tap(round(sw * 0.57), round(sh * 0.43))
        ctx.human_pause("Đã đóng bảng nhạc để quay lại màn hình chỉnh video")


def _switch_position_and_state(session, nodes: list[dict[str, str]], label, sw: int, sh: int):
    center = _node_center(label)
    if center is None:
        return None
    for node in nodes:
        position = _node_center(node)
        if (
            position
            and ("Switch" in node.get("cls", "") or "CheckBox" in node.get("cls", ""))
            and position[0] > sw * 0.75
            and abs(position[1] - center[1]) <= sh * 0.025
        ):
            return position, node.get("checked") == "true"

    x, y = round(sw * 0.91), center[1]
    try:
        png = session.controller._adb_bytes(session.serial, "exec-out", "screencap", "-p", timeout=12)
        with Image.open(BytesIO(png)) as source:
            if source.size != (sw, sh):
                return None
            radius = max(8, round(sw * 0.035))
            area = source.convert("RGB").crop((x - radius, y - radius, x + radius, y + radius))
            pixels = tuple(area.getdata())
    except (OSError, TimeoutExpired):
        return None
    cyan = sum(red < 125 and green > 140 and blue > 155 and blue > red + 55 for red, green, blue in pixels)
    grey = sum(165 <= red <= 225 and abs(red - green) < 10 and abs(green - blue) < 10 for red, green, blue in pixels)
    if cyan > len(pixels) * 0.10:
        return (x, y), True
    if grey > len(pixels) * 0.10:
        return (x, y), False
    return None


def _configure_upload_options(ctx: ActionContext, session) -> None:
    choices = (
        (re.compile(r"^(?:allow high-quality uploads|cho phép tải lên chất lượng cao)$", re.I), True),
        (re.compile(r"^(?:save to device|lưu vào thiết bị)$", re.I), False),
    )
    _, button = _wait_for_node(ctx, session, _MORE_OPTIONS, attempts=5)
    if button is None or not session.tap_node(button):
        raise AutopostStepError("Không mở được More options trước khi đăng.")
    ctx.human_pause("Đã mở More options")

    for pattern, enabled in choices:
        for attempt in range(5):
            ctx.check_cancelled()
            nodes = session.dump_nodes()
            sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
            row = find_node(nodes, pattern, enabled_only=False)
            switch = _switch_position_and_state(session, nodes, row, sw, sh) if row is not None else None
            if switch is not None and switch[1] == enabled:
                break
            if switch is not None:
                session.tap(*switch[0])
                ctx.human_pause(f"Đã chỉnh tùy chọn '{row.get('text') or row.get('desc')}'")
            elif attempt < 3:
                session.swipe(round(sw * 0.48), round(sh * 0.86), round(sw * 0.48), round(sh * 0.63))
                time.sleep(0.7)
        else:
            raise AutopostStepError("Không xác nhận được tùy chọn chất lượng tải lên hoặc lưu video trên thiết bị.")

    nodes = session.dump_nodes()
    sw, _ = get_screen_size(nodes, getattr(session, "device_spec", None))
    popup_title = _options_sheet_title(nodes, sw)
    center = _node_center(popup_title) if popup_title is not None else None
    if center is None:
        raise AutopostStepError("Không xác định được vị trí đóng More options.")
    session.tap(round(sw * 0.94), center[1])
    ctx.human_pause("Đã đóng More options")


def _options_sheet_title(nodes: list[dict[str, str]], screen_w: int):
    for title in reversed(find_all_nodes(nodes, _MORE_OPTIONS)):
        point = _node_center(title)
        bounds = parse_bounds(title.get("bounds", ""))
        if (
            point is not None and bounds and bounds[2] - bounds[0] < screen_w * 0.65
            and screen_w * 0.35 < point[0] < screen_w * 0.65
        ):
            return title
    return None


def _schedule_one_video_on_android(
    ctx: ActionContext,
    session,
    video_path: Path,
    slot_dt: datetime,
    base_caption: str,
    hashtags: str,
    index: int,
    total: int,
) -> None:
    slot_label = slot_dt.strftime("%d/%m/%Y %H:%M")
    ctx.progress(f"[{index}/{total}] Đang đẩy video '{video_path.name}' vào MuMuPlayer để lên lịch lúc {slot_label}...")

    if session.studio_package and session.active_package != session.studio_package:
        session.launch_package(session.studio_package)
        ctx.human_pause("Mở ứng dụng TikTok Studio")
    elif not session.active_package or session.foreground_package() != session.active_package:
        session.launch_studio_or_tiktok()
        ctx.human_pause("Mở ứng dụng lên lịch")

    session.push_media(video_path, clear_first=True)
    ctx.human_pause(f"Đã nạp video '{video_path.name}' vào MuMuPlayer")

    ctx.human_pause("Chờ trước khi nhấn vào Upload trên trang chủ TikTok Studio")

    # Create có thể mở trang công cụ, nơi cần bấm Upload thêm một lần.
    for _ in range(9):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        if find_node(nodes, _GALLERY) is not None:
            break
        if _dismiss_common_popups(session, nodes):
            ctx.human_pause("Đã đóng hộp thoại")
            continue
        btn = _find_create_upload_node(nodes)
        if btn is not None and _tap_upload_or_create(session, nodes, btn):
            ctx.human_pause("Đã nhấn Upload hoặc mở Create")
            continue
        if session.foreground_package() != session.active_package:
            capture_step_screenshot(ctx, f"07_studio_closed_{index}")
            raise AutopostStepError("TikTok Studio đã rời màn hình trước khi mở thư viện video.")
        time.sleep(1.2)
    else:
        capture_step_screenshot(ctx, f"07_create_missing_{index}")
        raise AutopostStepError("Không mở được thư viện Recents qua Create / Upload trên TikTok Studio.")

    ctx.emit_stage("07_video_choose", f"Đang chọn video {index}/{total} trong Recents.")
    video_mark = re.compile(r"\b\d{1,2}:\d{2}\b")
    for _ in range(10):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        if _dismiss_common_popups(session, nodes, allow_welcome=False):
            ctx.human_pause("Đã cấp quyền đọc video")
            continue
        if find_node(nodes, _GALLERY) is not None:
            sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
            thumb = _pick_first_video_thumbnail(nodes, sw, sh)
            if thumb is not None:
                thumb_bounds = parse_bounds(thumb.get("bounds", ""))
                durations = find_all_nodes(nodes, video_mark)
                stamped_video = thumb_bounds is not None and any(
                    (point := _node_center(node)) is not None
                    and thumb_bounds[0] <= point[0] <= thumb_bounds[2]
                    and thumb_bounds[1] <= point[1] <= thumb_bounds[3]
                    for node in durations
                )
                videos_tab = find_node(nodes, re.compile(r"^(?:videos|video)$", re.I))
                if not stamped_video and videos_tab is not None:
                    session.tap_node(videos_tab)
                    ctx.human_pause("Đã mở tab Videos để chỉ chọn video")
                    nodes = session.dump_nodes()
                    thumb = _pick_first_video_thumbnail(nodes, sw, sh) if find_node(nodes, _GALLERY) else None
                if thumb is not None and session.tap_node(thumb, bias_x=0.89, bias_y=0.13):
                    ctx.human_pause(f"Đã nhấn vòng chọn của video '{video_path.name}'")
                    break
        time.sleep(0.8)
    else:
        capture_step_screenshot(ctx, f"07_video_missing_{index}")
        raise AutopostStepError("Không tìm thấy video đã nạp trong thư viện MuMuPlayer.")

    nodes, next_button = _wait_for_node(ctx, session, _GALLERY_NEXT)
    if next_button is None or find_node(nodes, _GALLERY) is None or not session.tap_node(next_button):
        capture_step_screenshot(ctx, f"07_gallery_next_missing_{index}")
        raise AutopostStepError("Thư viện chưa xác nhận đúng một video với nút Next (1).")
    ctx.human_pause("Đã nhấn Next (1) để vào trình chỉnh video")

    ctx.emit_stage("07_video_edit", "Đang chọn nhạc và chỉnh âm lượng video.")
    _apply_editor_audio(ctx, session)
    for _ in range(3):
        nodes, next_button = _wait_for_node(ctx, session, _EDITOR_NEXT, attempts=5)
        if find_node(nodes, _SCHEDULE) is not None:
            break
        marker = find_node(nodes, re.compile(r"^(?:your story|add sound|tin của bạn)$", re.I))
        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
        point = _node_center(next_button) if next_button else None
        if marker is None or point is None or not (point[0] > sw * 0.55 and point[1] > sh * 0.85):
            break
        if session.tap_node(next_button):
            ctx.human_pause("Đã nhấn Next ở góc dưới bên phải trình chỉnh video")

    nodes, schedule = _wait_for_node(ctx, session, _SCHEDULE, attempts=8)
    if schedule is None:
        capture_step_screenshot(ctx, f"07_caption_missing_{index}")
        raise AutopostStepError("Chưa vào màn hình mô tả và Schedule post sau khi nhấn Next.")

    ctx.emit_stage("07_video_caption", "Đang nhập mô tả và hashtag.")
    caption = " ".join(part for part in (base_caption or video_path.stem, hashtags) if part).strip()
    editor = find_node(nodes, _CAPTION, cls_contains="EditText")
    if editor is None:
        placeholder = find_node(nodes, _CAPTION)
        if placeholder is not None and session.tap_node(placeholder):
            time.sleep(0.7)
            nodes = session.dump_nodes()
        fields = find_all_nodes(nodes, re.compile(r".*"), cls_contains="EditText")
        if len(fields) == 1:
            editor = fields[0]
    if editor is None:
        capture_step_screenshot(ctx, f"07_caption_missing_{index}")
        raise AutopostStepError("Không tìm thấy ô Add description trên màn hình đăng bài.")
    session.input_text(caption, node=editor, clear=True)
    ctx.human_pause("Đã nhập mô tả và hashtag")
    nodes = session.dump_nodes()
    if find_node(nodes, _SCHEDULE) is None:
        session.keyevent(4)
        time.sleep(0.7)

    ctx.emit_stage("07_video_schedule", f"Đang đặt lịch {slot_label}.")
    _, schedule = _wait_for_node(ctx, session, _SCHEDULE, attempts=7)
    if schedule is None or not session.tap_node(schedule):
        capture_step_screenshot(ctx, f"07_schedule_option_missing_{index}")
        raise AutopostStepError("Không mở được Schedule post trên màn hình đăng bài.")
    ctx.human_pause("Đã mở Schedule post")
    try:
        _configure_android_schedule_time(ctx, session, slot_dt)
        _configure_upload_options(ctx, session)
    except AutopostStepError:
        capture_step_screenshot(ctx, f"07_schedule_options_pending_{index}")
        raise

    ctx.emit_stage("07_video_post", f"Đang xác nhận đăng video theo lịch {slot_label}.")
    nodes = session.dump_nodes()
    submit = find_node(nodes, _POST, prefer_topmost=True)
    sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
    point = _node_center(submit) if submit else None
    if (
        not _configured_schedule_matches(nodes, slot_dt)
        or _options_sheet_title(nodes, sw) is not None
        or point is None
        or not (point[0] > sw * 0.55 and point[1] > sh * 0.85)
        or not session.tap_node(submit)
    ):
        capture_step_screenshot(ctx, f"07_submit_missing_{index}")
        raise AutopostStepError("Chưa xác nhận đúng lịch hoặc vị trí Post. Video chưa được gửi.")
    ctx.progress(f"Đã nhấn Post một lần với lịch hiển thị {slot_label}, đang chờ kết quả.")

    confirm_deadline = time.monotonic() + 90.0
    success = re.compile(
        r"(?:post|video)(?:\s+has\s+been|\s+is)?\s+scheduled\b|scheduled\s+successfully|đã\s+lên\s+lịch",
        re.I,
    )
    while time.monotonic() < confirm_deadline:
        ctx.check_cancelled()
        c_nodes = session.dump_nodes()
        if find_node(c_nodes, re.compile(r"^restore your experience$", re.I)) is not None:
            capture_step_screenshot(ctx, f"07_post_crash_{index}")
            raise AutopostStepError("TikTok Studio báo crash sau khi nhấn Post. Chưa xác nhận được video đã lên lịch.")
        if success.search(all_nodes_text(c_nodes)):
            return
        time.sleep(0.65)
    capture_step_screenshot(ctx, f"07_post_unconfirmed_{index}")
    raise AutopostStepError("Đã nhấn Post nhưng TikTok Studio chưa xác nhận đã lên lịch. Kiểm tra bài đã hẹn trước khi chạy lại.")


def run(ctx: ActionContext) -> ActionContext:
    """Chọn ngẫu nhiên video trong thư mục và lên lịch đăng bài trên MuMuPlayer (TikTok Studio)."""
    ctx.check_cancelled()
    if not ctx.logged_in:
        raise AutopostStepError("Tài khoản chưa đăng nhập nên không thể lên lịch đăng bài.")
    if not ctx.enable_schedule_posts:
        ctx.progress("Đã tắt tùy chọn Lên lịch đăng bài -> bỏ qua bước 07.")
        return ctx
    session = ctx.mumu_session
    if session is None:
        raise AutopostStepError("Phiên MuMuPlayer không còn hoạt động.")

    all_videos = list_videos_in_folder(ctx.videos_dir)
    if not all_videos:
        note = f"Chưa có file video (.mp4/.mov/.mkv/.webm) trong thư mục {ctx.videos_dir} để lên lịch"
        ctx.notes.append(note)
        ctx.progress(f"⚠️ {note}")
        return ctx

    limit = max(1, int(ctx.videos_per_account))
    if ctx.random_video_order:
        selected_videos = pick_random_videos_in_folder(ctx.videos_dir, limit)
        ctx.progress(
            f"Đã chọn ngẫu nhiên {len(selected_videos)} video: {', '.join(v.name for v in selected_videos)}"
        )
    else:
        selected_videos = all_videos[:limit]

    slots = compute_schedule_slots(
        len(selected_videos),
        start_time=ctx.schedule_start_time,
        min_interval_minutes=ctx.interval_min_minutes,
        max_interval_minutes=ctx.interval_max_minutes,
    )

    ctx.emit_stage(
        ACTION_NAME,
        f"Bắt đầu lên lịch {len(selected_videos)} video trên MuMuPlayer (bài đầu: {slots[0]:%d/%m/%Y %H:%M})",
    )

    for idx, (video_path, slot_dt) in enumerate(zip(selected_videos, slots), start=1):
        ctx.check_cancelled()
        slot_label = slot_dt.strftime("%d/%m/%Y %H:%M")
        base_caption, hashtags = split_caption_and_hashtags(
            captions_file=ctx.captions_file,
            default_hashtags=ctx.default_hashtags,
        )
        base_caption = base_caption or video_path.stem
        caption_text = f"{base_caption} {hashtags}".strip()

        _schedule_one_video_on_android(
            ctx,
            session,
            video_path,
            slot_dt,
            base_caption,
            hashtags,
            idx,
            len(selected_videos),
        )

        capture_step_screenshot(ctx, f"07_scheduled_{idx}")
        ctx.scheduled_videos.append(
            {
                "video": video_path.name,
                "scheduled_at": slot_label,
                "caption": caption_text,
            }
        )
        summary_str = f"{ctx.scheduled_videos[0]['scheduled_at']} -> {ctx.scheduled_videos[-1]['scheduled_at']}"
        last_sched_at = ctx.scheduled_videos[-1]["scheduled_at"]
        ctx.emit_fields(
            {
                "scheduled_count": len(ctx.scheduled_videos),
                "last_scheduled_count": len(ctx.scheduled_videos),
                "last_scheduled_date": last_sched_at,
                "schedule_summary": summary_str,
            }
        )
        ctx.progress(f"✅ [{idx}/{len(selected_videos)}] Đã lên lịch thành công '{video_path.name}' lúc {slot_label}!")

        if ctx.move_scheduled_videos:
            try:
                _archive_scheduled_video(video_path)
            except OSError as err:
                ctx.progress(f"⚠️ Không chuyển được video vào _scheduled/: {err}")
        try:
            session.clear_media()
        except Exception:
            pass

        if idx < len(selected_videos):
            ctx.human_pause("Nghỉ trước khi lên lịch video tiếp theo")

    return ctx
