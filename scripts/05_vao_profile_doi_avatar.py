"""Hành động 05: Vào trang Profile trên MuMuPlayer (TikTok Studio / TikTok), mở Sửa hồ sơ và thay Ảnh đại diện."""

from __future__ import annotations

import importlib
import re
import time

from autopost.browser.mumu_engine import all_nodes_text, find_node, parse_bounds
from scripts.context import (
    ActionContext,
    AutopostStepError,
    capture_step_screenshot,
    pick_random_avatar,
)

ACTION_NAME = "05_vao_profile_doi_avatar"

_login_mod = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")
_dismiss_common_popups = _login_mod._dismiss_common_popups

_EDIT_PROFILE_SCREEN_RE = re.compile(
    r"edit\s*profile|sửa\s*hồ\s*sơ|chỉnh\s*sửa\s*hồ\s*sơ|change\s*photo|thay\s*đổi\s*ảnh",
    re.IGNORECASE,
)
_PROFILE_TAB_RE = re.compile(r"^(?:profile|hồ\s*sơ|account|tài\s*khoản)$", re.IGNORECASE)
_MANAGE_TAB_RE = re.compile(r"^(?:manage|quản\s*lý)$", re.IGNORECASE)
_EDIT_BTN_RE = re.compile(r"^(?:edit\s*profile|sửa\s*hồ\s*sơ|chỉnh\s*sửa\s*hồ\s*sơ)$", re.IGNORECASE)
_CHANGE_PHOTO_SHEET_RE = re.compile(
    r"^(?:take\s+photo|select\s+from\s+gallery|choose\s+from\s+library|choose\s+from\s+gallery|"
    r"select\s+from\s+album|choose\s+from\s+album|upload\s+photo|view\s+photo|"
    r"chụp\s+ảnh|chọn\s+từ\s+thư\s+viện|chọn\s+từ\s+album|tải\s+ảnh\s+lên|xem\s+ảnh)$",
    re.IGNORECASE,
)
_GALLERY_OPTION_RE = re.compile(
    r"select\s+from\s+gallery|choose\s+from\s+(?:library|gallery|album)|select\s+from\s+album|"
    r"upload\s+(?:photo|from\s+gallery)|^(?:gallery|album|photos)$|"
    r"chọn\s+từ\s+(?:thư\s+viện|album)|tải\s+ảnh\s+lên|thư\s+viện(?:\s+ảnh)?",
    re.IGNORECASE,
)
_GALLERY_OPTION_EXCLUDE_RE = re.compile(
    r"take\s+photo|view\s+photo|change\s+photo|chụp\s+ảnh|xem\s+ảnh|thay\s*đổi\s*ảnh",
    re.IGNORECASE,
)


def _node_matches_exact(node: dict[str, str], pattern: re.Pattern[str]) -> bool:
    """Kiểm tra text hoặc desc khớp chính xác pattern (không nối gộp text+desc gây trượt fullmatch)."""
    txt = (node.get("text") or "").strip()
    desc = (node.get("desc") or "").strip()
    return bool((txt and pattern.fullmatch(txt)) or (desc and pattern.fullmatch(desc)))


def get_screen_size(
    nodes: list[dict[str, str]],
    device_spec: dict[str, str] | None = None,
) -> tuple[int, int]:
    """Xác định kích thước màn hình (width, height) từ thông số thiết bị MuMu hoặc cây XML."""
    max_x2 = 0
    max_y2 = 0
    for n in nodes:
        rect = parse_bounds(n.get("bounds", ""))
        if rect:
            max_x2 = max(max_x2, rect[2])
            max_y2 = max(max_y2, rect[3])
    if isinstance(device_spec, dict):
        try:
            w = int(device_spec.get("resolution_width") or 0)
            h = int(device_spec.get("resolution_height") or 0)
            if w >= 300 and h >= 500:
                return max(w, max_x2), max(h, max_y2)
        except (TypeError, ValueError):
            pass
    if max_x2 >= 300 and max_y2 >= 500:
        return max(720, max_x2), max(1280, max_y2)
    return 720, 1280


def has_change_photo_bottom_sheet(nodes: list[dict[str, str]]) -> bool:
    """Trả về True khi layer bottom-sheet 'Take photo / Select from Gallery / View photo' đang nổi lên."""
    return find_node(nodes, _CHANGE_PHOTO_SHEET_RE, prefer_topmost=True) is not None


def find_select_from_gallery_option(nodes: list[dict[str, str]]) -> dict[str, str] | None:
    """Tìm dòng 'Select from Gallery' / 'Chọn từ thư viện' trên layer Change photo."""
    for n in reversed(nodes):
        if n.get("enabled") == "false" or "EditText" in n.get("cls", ""):
            continue
        txt = (n.get("text") or "").strip()
        desc = (n.get("desc") or "").strip()
        combined = f"{txt} {desc}".strip()
        if not combined or _GALLERY_OPTION_EXCLUDE_RE.search(combined):
            continue
        if (txt and _GALLERY_OPTION_RE.search(txt)) or (desc and _GALLERY_OPTION_RE.search(desc)):
            return n
    return None


def find_edit_profile_photo_targets(
    nodes: list[dict[str, str]],
    screen_w: int,
    screen_h: int,
) -> list[tuple[dict[str, str] | None, tuple[int, int] | None, str]]:
    """Tạo danh sách điểm bấm ưu tiên trên Edit profile để mở hộp thoại đổi ảnh ('Change photo' & vòng tròn camera)."""
    targets: list[tuple[dict[str, str] | None, tuple[int, int] | None, str]] = []
    seen_centers: list[tuple[int, int]] = []

    def _center_of(node: dict[str, str] | None, xy: tuple[int, int] | None) -> tuple[int, int] | None:
        if node is not None:
            rect = parse_bounds(node.get("bounds", ""))
            if rect:
                return ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)
        return xy

    def _add_target(node: dict[str, str] | None, xy: tuple[int, int] | None, label: str) -> None:
        c = _center_of(node, xy)
        if c is not None:
            for scx, scy in seen_centers:
                if abs(c[0] - scx) <= 25 and abs(c[1] - scy) <= 25:
                    return
            seen_centers.append(c)
        targets.append((node, xy, label))

    exact_pat = re.compile(r"^(?:change\s*photo|thay\s*đổi\s*ảnh|đổi\s*ảnh)$", re.I)
    broad_pat = re.compile(r"change\s*photo|thay\s*đổi\s*ảnh|đổi\s*ảnh|photo|ảnh\s*hồ\s*sơ", re.I)

    change_photo_node = find_node(nodes, exact_pat, clickable_only=True, prefer_topmost=True)
    if change_photo_node is None:
        change_photo_node = find_node(nodes, exact_pat, prefer_topmost=True)
    if change_photo_node is None:
        for n in reversed(nodes):
            if n.get("enabled") == "false" or "EditText" in n.get("cls", ""):
                continue
            if broad_pat.search(n.get("text", "")) or broad_pat.search(n.get("desc", "")):
                change_photo_node = n
                break

    change_photo_y1 = 0
    if change_photo_node is not None:
        cp_rect = parse_bounds(change_photo_node.get("bounds", ""))
        if cp_rect:
            change_photo_y1 = cp_rect[1]
        _add_target(change_photo_node, None, "Change photo")

    # Vòng tròn camera / avatar nằm ngay phía trên chữ 'Change photo'
    max_cam_y2 = (change_photo_y1 + 40) if change_photo_y1 > 0 else int(screen_h * 0.36)
    min_cam_y1 = int(screen_h * 0.08)
    min_cam_w = int(screen_w * 0.12)
    max_cam_w = int(screen_w * 0.48)
    cam_candidates: list[tuple[int, int, dict[str, str]]] = []
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        cls = n.get("cls", "")
        if "TextView" in cls or "EditText" in cls:
            continue
        if not any(k in cls for k in ("ImageView", "ImageButton", "FrameLayout", "ViewGroup", "View")):
            continue
        combined = f"{n.get('id', '')} {n.get('desc', '')} {n.get('text', '')}".lower()
        if any(ex in combined for ex in ("back", "close", "edit")):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        x1, y1, x2, y2 = rect
        w, h = x2 - x1, y2 - y1
        cx = (x1 + x2) // 2
        if not (y1 >= min_cam_y1 and y2 <= max_cam_y2):
            continue
        if not (screen_w * 0.25 <= cx <= screen_w * 0.75):
            continue
        if not (min_cam_w <= w <= max_cam_w and min_cam_w <= h <= max_cam_w):
            continue
        ratio = w / max(1, h)
        if not (0.6 <= ratio <= 1.6):
            continue
        prio = 0 if (n.get("clickable") == "true" or "ImageView" in cls or "ImageButton" in cls) else 1
        cam_candidates.append((prio, abs(cx - screen_w // 2), n))

    if cam_candidates:
        cam_candidates.sort(key=lambda item: (item[0], item[1]))
        _add_target(cam_candidates[0][2], None, "biểu tượng camera")

    cam_fallback_y = (
        max(int(screen_h * 0.14), change_photo_y1 - int(screen_h * 0.085))
        if change_photo_y1 > 0
        else int(screen_h * 0.20)
    )
    _add_target(None, (screen_w // 2, cam_fallback_y), "tọa độ vòng tròn camera")

    for n in nodes:
        if n.get("enabled") == "false":
            continue
        if "avatar" in f"{n.get('id', '')} {n.get('desc', '')}".lower():
            rect = parse_bounds(n.get("bounds", ""))
            if rect and rect[1] < screen_h * 0.45:
                _add_target(n, None, "vùng avatar")

    return targets


def _is_on_profile_screen(nodes: list[dict[str, str]]) -> bool:
    txt = all_nodes_text(nodes)
    has_stats = bool(re.search(r"followers?|người\s*theo\s*dõi", txt, re.I)) and bool(
        re.search(r"likes?|lượt\s*thích", txt, re.I)
    )
    has_edit = find_node(nodes, _EDIT_BTN_RE) is not None
    return has_stats or has_edit


def _is_on_edit_profile_screen(nodes: list[dict[str, str]], *, allow_overlay: bool = False) -> bool:
    if not allow_overlay and has_change_photo_bottom_sheet(nodes):
        return False
    txt = all_nodes_text(nodes)
    has_header = bool(re.search(r"^(?:edit\s*profile|sửa\s*hồ\s*sơ|chỉnh\s*sửa\s*hồ\s*sơ)$", txt, re.I | re.M))
    has_fields = bool(re.search(r"change\s*photo|thay\s*đổi\s*ảnh|tap\s+to\s+change|nhấn\s+để\s+thay", txt, re.I)) or (
        bool(re.search(r"\b(?:bio|tiểu\s*sử)\b", txt, re.I))
        and bool(re.search(r"\b(?:username|tên\s*người\s*dùng)\b", txt, re.I))
    ) or (
        bool(re.search(r"\b(?:name|tên)\b", txt, re.I))
        and bool(re.search(r"\b(?:username|tên\s*người\s*dùng)\b", txt, re.I))
    )
    return has_header and has_fields


def _is_on_manage_screen(nodes: list[dict[str, str]], screen_h: int) -> bool:
    """Trả về True khi đang ở màn hình Manage (có tiêu đề Manage, tab Posts+Comments hoặc bộ lọc Manage)."""
    for n in nodes:
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[1] >= screen_h * 0.22:
            continue
        if _node_matches_exact(n, _MANAGE_TAB_RE):
            return True

    has_posts = False
    has_comments = False
    for n in nodes:
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[1] >= screen_h * 0.35:
            continue
        if _node_matches_exact(n, re.compile(r"^(?:posts|bài\s*viết)$", re.I)):
            has_posts = True
        elif _node_matches_exact(n, re.compile(r"^(?:comments|bình\s*luận)$", re.I)):
            has_comments = True
    if has_posts and has_comments:
        return True

    txt = all_nodes_text(nodes)
    if re.search(r"sort\s+by", txt, re.I) and re.search(r"privacy", txt, re.I):
        return True
    if re.search(r"no\s+posts\s+yet|create\s+your\s+first\s+tiktok\s+post", txt, re.I):
        return True
    return False


def find_manage_bottom_tab(
    nodes: list[dict[str, str]],
    screen_w: int,
    screen_h: int,
) -> tuple[dict[str, str] | None, tuple[int, int]]:
    """Tìm tab 'Manage' ở góc dưới bên phải thanh điều hướng TikTok Studio."""
    bottom_matches: list[tuple[int, dict[str, str]]] = []
    any_matches: list[tuple[int, dict[str, str]]] = []
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        if not _node_matches_exact(n, _MANAGE_TAB_RE):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        if rect[1] >= screen_h * 0.85:
            bottom_matches.append((rect[0], n))
        elif rect[1] >= screen_h * 0.65:
            any_matches.append((rect[0], n))

    chosen_list = bottom_matches or any_matches
    if chosen_list:
        _, node = max(chosen_list, key=lambda item: item[0])
        rect = parse_bounds(node.get("bounds", ""))
        assert rect is not None
        return node, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    return None, (int(screen_w * 0.90), int(screen_h * 0.96))


def find_studio_avatar_icon(
    nodes: list[dict[str, str]],
    screen_w: int,
    screen_h: int,
) -> tuple[dict[str, str] | None, tuple[int, int]]:
    """Tìm biểu tượng profile (hình tròn) ở góc trên bên phải của màn hình Manage trên TikTok Studio."""
    excluded_kw = ("search", "find", "back", "close", "help", "bell", "notif", "setting", "manage")
    avatar_kw = ("avatar", "profile", "account", "user_head", "me_icon", "head_icon")

    manage_header_rect: tuple[int, int, int, int] | None = None
    for n in nodes:
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[1] >= screen_h * 0.22:
            continue
        if _node_matches_exact(n, _MANAGE_TAB_RE):
            manage_header_rect = rect
            break

    manage_cy = (manage_header_rect[1] + manage_header_rect[3]) // 2 if manage_header_rect else int(screen_h * 0.095)
    manage_band_tol = max(50, (manage_header_rect[3] - manage_header_rect[1])) if manage_header_rect else int(screen_h * 0.07)

    # Ưu tiên 1: Node ở góc trên bên phải có id/desc mang nghĩa avatar / profile
    for n in reversed(nodes):
        if n.get("enabled") == "false":
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[1] >= screen_h * 0.22 or rect[3] > screen_h * 0.26 or rect[0] < screen_w * 0.60:
            continue
        combined = f"{n.get('id', '')} {n.get('desc', '')}".lower()
        if any(ex in combined for ex in excluded_kw):
            continue
        if any(k in combined for k in avatar_kw):
            return n, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    # Ưu tiên 2: Icon hình vuông/tròn (ImageView/View không phải TextView) cùng hàng ngang header ở nửa bên phải
    candidates: list[tuple[tuple[int, int, int, int], dict[str, str]]] = []
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        cls = n.get("cls", "")
        if "TextView" in cls:
            continue
        combined = f"{n.get('id', '')} {n.get('desc', '')} {n.get('text', '')}".lower()
        if any(ex in combined for ex in excluded_kw):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        x1, y1, x2, y2 = rect
        w, h = x2 - x1, y2 - y1
        cy = (y1 + y2) // 2
        if manage_header_rect is not None:
            if abs(cy - manage_cy) > manage_band_tol:
                continue
        elif not (screen_h * 0.03 <= cy <= screen_h * 0.16):
            continue
        if x1 < screen_w * 0.65:
            continue
        if not (24 <= w <= screen_w * 0.22 and 24 <= h <= screen_h * 0.14):
            continue
        ratio = w / max(1, h)
        if not (0.6 <= ratio <= 1.5):
            continue
        if n.get("clickable") == "true" or "ImageView" in cls or "ImageButton" in cls or "ViewGroup" in cls:
            candidates.append((rect, n))

    if candidates:
        rect, node = max(candidates, key=lambda item: item[0][2])
        return node, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    # Ưu tiên 3: Tọa độ dự phòng góc trên bên phải cùng hàng ngang với chữ Manage
    return None, (int(screen_w * 0.915), manage_cy)


def _extract_handle_from_nodes(nodes: list[dict[str, str]]) -> str:
    for n in nodes:
        for val in (n.get("text", ""), n.get("desc", "")):
            m = re.search(r"@[A-Za-z0-9._]{2,}", val)
            if m:
                return m.group(0)
    return ""


def _find_pencil_or_edit_node(nodes: list[dict[str, str]]) -> dict[str, str] | None:
    btn = find_node(nodes, _EDIT_BTN_RE, prefer_topmost=True)
    if btn is not None and "EditText" not in btn.get("cls", ""):
        return btn
    # Tìm icon cái bút theo resource-id / content-desc ở phần đầu màn hình
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        combined = f"{n.get('id','')} {n.get('desc','')} {n.get('text','')}".lower()
        if any(ex in combined for ex in ("share", "chia sẻ", "settings", "cài đặt", "follow", "back", "close")):
            continue
        if any(k in combined for k in ("edit_profile", "edit-profile", "pencil", "iv_edit", "btn_edit")):
            rect = parse_bounds(n.get("bounds", ""))
            if rect and rect[1] < 900:
                return n
    return None


def navigate_to_android_profile(ctx: ActionContext, session) -> str:
    """Điều hướng sang màn hình Profile: Home -> Manage (góc dưới bên phải) -> Avatar tròn (góc trên bên phải) -> Profile."""
    manage_tapped = False
    avatar_node_tried = False

    for _ in range(5):
        nodes = session.dump_nodes()
        _dismiss_common_popups(session, nodes)
        if _is_on_profile_screen(nodes) or _is_on_edit_profile_screen(nodes, allow_overlay=True):
            handle = _extract_handle_from_nodes(nodes)
            if handle:
                ctx.detected_username = handle
                ctx.emit_fields({"username": handle})
            return handle

        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))

        if _is_on_manage_screen(nodes, sh) or manage_tapped:
            avatar_node, avatar_xy = find_studio_avatar_icon(nodes, sw, sh)
            if not avatar_node_tried and avatar_node is not None:
                session.tap_node(avatar_node)
            elif not avatar_node_tried:
                session.tap(avatar_xy[0], avatar_xy[1])
            else:
                session.tap(int(sw * 0.915), avatar_xy[1])
            avatar_node_tried = True
            ctx.human_pause("Đã nhấn vào biểu tượng profile (hình tròn) ở góc trên bên phải")
            continue

        manage_node, manage_xy = find_manage_bottom_tab(nodes, sw, sh)
        if manage_node is not None:
            session.tap_node(manage_node)
            manage_tapped = True
            ctx.human_pause("Đã nhấn vào mục Manage ở góc dưới bên phải")
            continue

        prof_tab = find_node(nodes, _PROFILE_TAB_RE, prefer_topmost=True)
        if prof_tab is not None:
            session.tap_node(prof_tab)
            ctx.human_pause("Đã nhấn vào mục Profile / Hồ sơ")
            continue

        # Fallback cho màn hình TikTok Studio chưa dump thấy nhãn Manage: bấm tọa độ góc dưới phải
        if find_node(nodes, re.compile(r"^(?:home|analytics|create|inbox|upload)$", re.I)) is not None:
            session.tap(manage_xy[0], manage_xy[1])
            manage_tapped = True
            ctx.human_pause("Đã nhấn vào mục Manage ở góc dưới bên phải")
            continue

        avatar_node, _ = find_studio_avatar_icon(nodes, sw, sh)
        if avatar_node is not None:
            session.tap_node(avatar_node)
            avatar_node_tried = True
            ctx.human_pause("Đã nhấn vào biểu tượng profile (hình tròn) ở góc trên bên phải")
            continue

        time.sleep(1.2)

    nodes = session.dump_nodes()
    handle = _extract_handle_from_nodes(nodes)
    if handle:
        ctx.detected_username = handle
        ctx.emit_fields({"username": handle})
    return handle


def open_android_edit_profile(ctx: ActionContext, session) -> None:
    """Mở màn hình Sửa hồ sơ (Edit profile) bằng nút 'Edit profile' / cái bút trên MuMuPlayer."""
    nodes = session.dump_nodes()
    if _is_on_edit_profile_screen(nodes):
        return

    navigate_to_android_profile(ctx, session)
    for _ in range(3):
        nodes = session.dump_nodes()
        if _is_on_edit_profile_screen(nodes):
            return
        edit_btn = _find_pencil_or_edit_node(nodes)
        if edit_btn is not None:
            session.tap_node(edit_btn)
            ctx.human_pause("Đã nhấn vào 'Edit profile'")
            if _is_on_edit_profile_screen(session.dump_nodes()):
                return
        time.sleep(1.0)

    # Nếu đang dùng TikTok Studio nhưng bản APK không có nút Edit profile -> chuyển sang app TikTok chính (nếu có)
    if session.tiktok_package and session.active_package != session.tiktok_package:
        ctx.progress(
            f"Không thấy nút Edit profile trong {session.active_package} -> chuyển sang app TikTok ({session.tiktok_package}) để sửa Profile..."
        )
        session.launch_package(session.tiktok_package)
        ctx.human_pause("Chờ app TikTok mở xong")
        navigate_to_android_profile(ctx, session)
        for _ in range(3):
            nodes = session.dump_nodes()
            if _is_on_edit_profile_screen(nodes):
                return
            edit_btn = _find_pencil_or_edit_node(nodes)
            if edit_btn is not None:
                session.tap_node(edit_btn)
                ctx.human_pause("Đã nhấn vào 'Edit profile' trên app TikTok")
                if _is_on_edit_profile_screen(session.dump_nodes()):
                    return
            time.sleep(1.0)

    capture_step_screenshot(ctx, "05_edit_profile_missing")
    raise AutopostStepError("Không tìm thấy nút Edit profile / Sửa hồ sơ trên MuMuPlayer.")


_GALLERY_EXCLUDE_CTRL_RE = re.compile(
    r"camera|take\s+photo|chụp\s+ảnh|close|back|cancel|next|confirm|save|search|setting|manage|delete|trash",
    re.IGNORECASE,
)
_GALLERY_TAB_TEXT_RE = re.compile(
    r"^(?:all|photos|videos|albums|recents|gallery|tất\s+cả|ảnh|video)$",
    re.IGNORECASE,
)
_GALLERY_MEDIA_KW_RE = re.compile(
    r"photo|image|media|thumb|gallery|cover|mime",
    re.IGNORECASE,
)


def _pick_first_gallery_thumbnail(
    nodes: list[dict[str, str]],
    screen_w: int = 720,
    screen_h: int = 1280,
) -> dict[str, str] | None:
    if has_change_photo_bottom_sheet(nodes) or _is_on_edit_profile_screen(nodes, allow_overlay=True):
        return None
    min_y1 = int(screen_h * 0.10)
    # Recents đặt hàng ảnh sát tiêu đề, kể cả trên màn hình cao.
    recents_header = find_node(nodes, re.compile(r"^(?:recents|gần\s+đây)(?:\s+down)?$", re.I))
    if recents_header is not None:
        header_bounds = parse_bounds(recents_header.get("bounds", ""))
        if header_bounds and 0 < header_bounds[3] < min_y1:
            min_y1 = header_bounds[3]
    max_y2 = int(screen_h * 0.92)
    min_w = max(80, int(screen_w * 0.14))
    max_w = max(min_w + 50, int(screen_w * 0.55))
    min_h = max(80, int(screen_w * 0.14))
    max_h = max(min_h + 50, int(screen_h * 0.48))

    candidates: list[tuple[int, int, int, dict[str, str]]] = []
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        cls = n.get("cls", "")
        if not any(k in cls for k in ("ImageView", "ViewGroup", "FrameLayout", "RelativeLayout", "LinearLayout", "View")):
            continue
        txt = (n.get("text") or "").strip()
        if txt and _GALLERY_TAB_TEXT_RE.fullmatch(txt):
            continue
        combined = f"{txt} {n.get('desc', '')} {n.get('id', '')}".strip()
        if combined and _GALLERY_EXCLUDE_CTRL_RE.search(combined):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        x1, y1, x2, y2 = rect
        w, h = x2 - x1, y2 - y1
        if not (y1 >= min_y1 and y2 <= max_y2 and min_w <= w <= max_w and min_h <= h <= max_h):
            continue
        ratio = w / max(1, h)
        if not (0.45 <= ratio <= 2.2):
            continue
        desc_id = f"{n.get('desc', '')} {n.get('id', '')}".strip()
        priority = 0 if ("ImageView" in cls or (desc_id and _GALLERY_MEDIA_KW_RE.search(desc_id))) else 1
        candidates.append((priority, y1, x1, n))

    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    return candidates[0][3]


def _is_picker_opened(nodes: list[dict[str, str]]) -> bool:
    return (
        has_change_photo_bottom_sheet(nodes)
        or find_select_from_gallery_option(nodes) is not None
        or not _is_on_edit_profile_screen(nodes, allow_overlay=True)
    )


def _save_avatar_after_next(ctx: ActionContext, session, point: tuple[int, int]) -> None:
    save = re.compile(r"^(?:save|lưu)$", re.I)
    save_and_post = re.compile(r"^(?:save\s*(?:&|and)\s*post|lưu\s*(?:&|và)\s*đăng)$", re.I)
    story_option = re.compile(r"^(?:post this photo to (?:your )?story|đăng ảnh này lên (?:tin|story)(?: của bạn)?)$", re.I)
    story_confirmation_copy = re.compile(
        r"your\s+account\s+is\s+set\s+to\s+(?:public|private)|"
        r"your\s+videos\s+will\s+be\s+public|"
        r"i\s+just\s+uploaded\s+a\s+new\s+profile\s+photo|"
        r"tài\s+khoản\s+của\s+bạn[^\n]*(?:công\s+khai|riêng\s+tư)",
        re.I,
    )
    story_enabled = False
    x, y = point

    for _ in range(6):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        save_button = find_node(nodes, save_and_post, prefer_topmost=True)
        if save_button is not None:
            rect = parse_bounds(save_button.get("bounds", ""))
            if rect is not None:
                # Một số bản tách nhãn Save khỏi vùng bấm của nút.
                regions = [rect]
                label_left, label_top, label_right, label_bottom = rect
                for node in nodes:
                    if node.get("clickable") != "true" or node.get("enabled") == "false":
                        continue
                    parent = parse_bounds(node.get("bounds", ""))
                    if parent is None:
                        continue
                    left, top, right, bottom = parent
                    if left <= label_left <= label_right <= right and top <= label_top <= label_bottom <= bottom:
                        regions.append(parent)
                left, top, right, bottom = min(
                    regions[1:] or regions,
                    key=lambda region: (region[2] - region[0]) * (region[3] - region[1]),
                )
                if left <= x < right and top <= y < bottom:
                    session.tap(x, y)
                    ctx.human_pause("Đã nhấn Save & post để lưu ảnh đại diện và đăng Story")
                    break
        elif not story_enabled and find_node(nodes, save) is not None:
            toggle = find_node(nodes, story_option)
            if toggle is not None and session.tap_node(toggle):
                story_enabled = True
                ctx.human_pause("Đã chọn đăng ảnh lên Story")
                continue
        time.sleep(0.5)
    else:
        capture_step_screenshot(ctx, "05_avatar_save_missing")
        raise AutopostStepError("Không xác nhận được nút Save & post tại vị trí đã nhấn Next trên màn hình cắt ảnh.")

    story_confirmed = False
    for _ in range(12):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        title = find_node(nodes, story_option, prefer_topmost=True)
        if title is not None and story_confirmation_copy.search(all_nodes_text(nodes)):
            # Nút của hộp thoại nằm sau tiêu đề trong cây UI. Crop có thể vẫn hiện bên dưới.
            title_index = next(index for index, node in enumerate(nodes) if node is title)
            confirmation_nodes = nodes[title_index + 1:]
            confirm_button = find_node(confirmation_nodes, save_and_post, prefer_topmost=True, enabled_only=False)
            if (
                not story_confirmed
                and confirm_button is not None
                and confirm_button.get("enabled") != "false"
                and session.tap_node(confirm_button)
            ):
                story_confirmed = True
                ctx.human_pause("Đã nhấn Save & post lần hai trên hộp thoại xác nhận đăng Story")
                continue
        elif find_node(nodes, save_and_post, enabled_only=False) is None and (
            _is_on_edit_profile_screen(nodes) or _is_on_profile_screen(nodes)
        ):
            return
        time.sleep(1.0)

    capture_step_screenshot(ctx, "05_avatar_save_pending")
    raise AutopostStepError("Đã nhấn Save & post nhưng chưa quay lại màn hình hồ sơ để đổi tên và tiểu sử.")


def run(ctx: ActionContext) -> ActionContext:
    """Mở Manage, vào Edit profile, chuyển ảnh vào MediaStore và đổi ảnh đại diện."""
    ctx.check_cancelled()
    if not ctx.logged_in:
        raise AutopostStepError("Tài khoản chưa đăng nhập thành công nên không thể sửa Profile.")
    session = ctx.mumu_session
    if session is None:
        raise AutopostStepError("Phiên MuMuPlayer không còn hoạt động.")
    if not ctx.enable_setup_profile or (
        not ctx.enable_change_avatar and not ctx.enable_change_name and not ctx.enable_change_bio
    ):
        ctx.progress("Đang chọn giữ nguyên Profile hiện tại -> bỏ qua thay Ảnh đại diện / mở Edit profile.")
        return ctx

    ctx.emit_stage(ACTION_NAME, "Đang vào Manage -> Avatar -> Edit profile trên TikTok Studio để đổi Ảnh đại diện")
    ctx.human_pause("Chờ ổn định sau khi vào TikTok Studio trước khi nhấn Manage")
    open_android_edit_profile(ctx, session)

    if not ctx.enable_change_avatar:
        ctx.progress("Đã tắt tùy chọn đổi Avatar -> giữ màn hình Edit profile cho bước 06.")
        return ctx

    avatar_path = pick_random_avatar(ctx.avatars_dir)
    if avatar_path is None:
        note = f"Bỏ qua đổi Avatar (chưa có file ảnh .jpg/.png/.webp trong {ctx.avatars_dir})"
        ctx.notes.append(note)
        ctx.progress(f"⚠️ {note}")
        return ctx

    # Giai đoạn 1: Đẩy & index ảnh vào MediaStore TRƯỚC khi mở hộp thoại chọn ảnh
    ctx.progress(f"Đang truyền ảnh đại diện '{avatar_path.name}' vào MuMuPlayer...")
    remote_media_path = session.push_media(avatar_path, clear_first=True)
    ctx.human_pause(f"Đã truyền & quét thư viện ảnh '{avatar_path.name}' vào bộ nhớ MuMuPlayer")

    # Giai đoạn 2: Nhấn 'Change photo' (hoặc vòng tròn camera phía trên) và xác minh hộp thoại đã mở
    nodes = session.dump_nodes()
    sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
    targets = find_edit_profile_photo_targets(nodes, sw, sh)
    if not targets:
        capture_step_screenshot(ctx, "05_avatar_btn_missing")
        raise AutopostStepError("Không tìm thấy nút 'Change photo' trong màn hình Edit profile.")

    picker_opened = False
    for attempt_idx in range(min(4, len(targets))):
        target_node, target_xy, target_label = targets[attempt_idx]
        if target_node is not None:
            session.tap_node(target_node)
        elif target_xy is not None:
            session.tap(target_xy[0], target_xy[1])

        if attempt_idx == 0:
            ctx.human_pause(f"Đã nhấn '{target_label}' (mở layer chọn ảnh từ dưới lên)")
        else:
            time.sleep(1.8)

        g_nodes = session.dump_nodes()
        if _dismiss_common_popups(session, g_nodes, allow_welcome=False):
            ctx.human_pause("Đã cấp quyền truy cập ảnh cho TikTok Studio")
            g_nodes = session.dump_nodes()

        if _is_picker_opened(g_nodes):
            picker_opened = True
            break

        ctx.progress(
            f"Màn hình vẫn đang ở Edit profile sau khi nhấn '{target_label}' -> thử bấm vùng khác..."
        )

    if not picker_opened:
        capture_step_screenshot(ctx, "05_change_photo_stuck")
        raise AutopostStepError(
            "Đã nhấn 'Change photo' và biểu tượng camera nhưng không mở được hộp thoại chọn ảnh trên MuMuPlayer."
        )

    # Giai đoạn 3: Chọn 'Select from Gallery' nếu bottom sheet đang mở
    for _ in range(5):
        g_nodes = session.dump_nodes()
        if _dismiss_common_popups(session, g_nodes, allow_welcome=False):
            ctx.human_pause("Đã cấp quyền truy cập ảnh cho TikTok Studio")
            continue
        if not has_change_photo_bottom_sheet(g_nodes) and not _is_on_edit_profile_screen(g_nodes, allow_overlay=True):
            break
        gal_opt = find_select_from_gallery_option(g_nodes)
        if gal_opt is not None:
            session.tap_node(gal_opt)
            ctx.human_pause("Đã nhấn 'Select from Gallery' trên layer chọn ảnh")
            after_nodes = session.dump_nodes()
            if not has_change_photo_bottom_sheet(after_nodes):
                break
            continue
        time.sleep(0.8)

    # Giai đoạn 4: Chọn ảnh đầu tiên (ảnh mới vừa push) trong Gallery
    thumb_picked = False
    last_gallery_nodes: list[dict[str, str]] = []
    for attempt in range(7):
        g_nodes = session.dump_nodes()
        last_gallery_nodes = g_nodes
        sw, sh = get_screen_size(g_nodes, getattr(session, "device_spec", None))
        if _dismiss_common_popups(session, g_nodes, allow_welcome=False):
            time.sleep(1.0)
            continue
        if has_change_photo_bottom_sheet(g_nodes):
            gal_opt = find_select_from_gallery_option(g_nodes)
            if gal_opt is not None:
                session.tap_node(gal_opt)
                time.sleep(1.0)
                continue
        thumb = _pick_first_gallery_thumbnail(g_nodes, sw, sh)
        if thumb is not None and session.tap_node(thumb):
            thumb_picked = True
            ctx.human_pause("Đã chọn ảnh đại diện mới trong thư viện")
            break
        if attempt == 1:
            for n in g_nodes:
                if n.get("enabled") == "false":
                    continue
                rect = parse_bounds(n.get("bounds", ""))
                if not rect or rect[1] >= sh * 0.28:
                    continue
                if _node_matches_exact(n, re.compile(r"^(?:photos|ảnh|all|tất\s+cả)$", re.I)):
                    session.tap_node(n)
                    time.sleep(0.8)
                    break
        elif attempt == 2 and hasattr(session, "rescan_media"):
            try:
                session.rescan_media(remote_media_path)
            except Exception:
                pass
        time.sleep(1.0)

    if not thumb_picked:
        capture_step_screenshot(ctx, "05_gallery_empty")
        summary_txt = re.sub(r"\s+", " ", all_nodes_text(last_gallery_nodes)).strip()[:220]
        if summary_txt:
            ctx.progress(f"Nội dung màn hình hiện tại khi tìm ảnh thất bại: {summary_txt}")
        raise AutopostStepError("Không tìm thấy ảnh đại diện trong thư viện MuMuPlayer.")

    # Giai đoạn 5: Xác nhận ảnh đã chọn, sau đó mở màn hình cắt ảnh.
    preview_next = re.compile(r"^(?:next|tiếp(?:\s+theo)?)\s*\([1-9][0-9]*\)$", re.I)
    for _ in range(8):
        c_nodes = session.dump_nodes()
        if find_node(c_nodes, preview_next) is not None or _is_on_edit_profile_screen(c_nodes):
            break
        if _dismiss_common_popups(session, c_nodes, allow_welcome=False):
            ctx.human_pause("Đã xử lý hộp thoại xác nhận quyền ảnh")
            continue
        confirm_btn = find_node(
            c_nodes,
            re.compile(
                r"^(?:confirm|next|save|done|ok|apply|use|crop|"
                r"xác\s*nhận|tiếp|lưu|xong|áp\s*dụng|dùng)$",
                re.I,
            ),
            prefer_topmost=True,
        )
        if confirm_btn is not None and "EditText" not in confirm_btn.get("cls", ""):
            session.tap_node(confirm_btn)
            ctx.human_pause("Đã xác nhận lưu ảnh đại diện mới")
            continue
        time.sleep(1.0)

    # Màn hình xem trước ảnh đã chọn hiển thị Next kèm số lượng, ví dụ Next (1).
    for node in session.dump_nodes():
        if node.get("enabled") == "false" or not _node_matches_exact(node, preview_next):
            continue
        bounds = parse_bounds(node.get("bounds", ""))
        if bounds is None:
            continue
        ctx.check_cancelled()
        left, top, right, bottom = bounds
        if session.tap_node(node):
            ctx.human_pause("Đã nhấn Next trên màn hình xem trước ảnh đại diện")
            _save_avatar_after_next(ctx, session, ((left + right) // 2, (top + bottom) // 2))
            break
    else:
        capture_step_screenshot(ctx, "05_avatar_next_missing")
        raise AutopostStepError("Không tìm thấy nút Next của ảnh đã chọn để tiếp tục Save & post.")

    ctx.chosen_avatar = avatar_path
    ctx.avatar_updated = True
    ctx.emit_fields({"avatar": avatar_path.name})
    capture_step_screenshot(ctx, "05_avatar_applied")

    if ctx.delete_avatar_after_use:
        try:
            avatar_path.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        session.clear_media()
    except Exception:
        pass

    return ctx
