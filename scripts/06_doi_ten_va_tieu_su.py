"""Hành động 06: Đổi Tên hiển thị (KHÔNG chỉnh Username) và Tiểu sử (Bio) trên MuMuPlayer."""

from __future__ import annotations

import importlib
import re
import time

from autopost.browser.mumu_engine import find_all_nodes, find_node, parse_bounds
from scripts.context import (
    ActionContext,
    AutopostStepError,
    capture_step_screenshot,
    generate_vietnamese_name,
    pick_random_bio,
)

ACTION_NAME = "06_doi_ten_va_tieu_su"

_avatar_mod = importlib.import_module("scripts.05_vao_profile_doi_avatar")
open_android_edit_profile = _avatar_mod.open_android_edit_profile
_is_on_edit_profile_screen = _avatar_mod._is_on_edit_profile_screen
_is_on_manage_screen = _avatar_mod._is_on_manage_screen
get_screen_size = _avatar_mod.get_screen_size


def _is_username_field_meta(meta: dict[str, str], known_handle: str = "") -> bool:
    """Trả về True nếu trường thuộc Username / TikTok ID (tuyệt đối không được chỉnh sửa)."""
    e2e = (meta.get("e2e") or "").lower()
    name_attr = (meta.get("name") or "").lower()
    id_attr = (meta.get("id") or "").lower()
    ph = (meta.get("placeholder") or "").lower()
    aria = (meta.get("aria_label") or "").lower()
    row_text = (meta.get("row_text") or "").lower()
    value = (meta.get("value") or "").strip()

    joined_attrs = f"{e2e} {name_attr} {id_attr} {ph} {aria}"
    if any(k in joined_attrs for k in ("username", "uniqueid", "tiktok id", "tên người dùng", "id tiktok")):
        return True
    if "tiktok.com/@" in row_text or "www.tiktok.com/@" in row_text:
        return True
    if any(k in row_text for k in ("username", "tên người dùng", "tiktok id", "id tiktok")):
        if not any(k in row_text for k in ("nickname", "biệt danh")) and not re.search(
            r"(?:^|\n|\|)\s*(?:name|tên)\b", row_text
        ):
            return True

    if known_handle:
        clean_known = known_handle.strip().lstrip("@").lower()
        clean_val = value.lstrip("@").lower()
        if clean_known and clean_val == clean_known:
            if not re.search(r"\b(?:name|tên|nickname|biệt\s*danh)\b", row_text):
                return True
    return False


def _is_name_field_meta(meta: dict[str, str]) -> bool:
    """Trả về True nếu trường là Tên hiển thị (Name / Nickname), không phải Username."""
    if _is_username_field_meta(meta):
        return False
    e2e = (meta.get("e2e") or "").lower()
    ph = (meta.get("placeholder") or "").strip().lower()
    aria = (meta.get("aria_label") or "").strip().lower()
    row_text = (meta.get("row_text") or "").lower()

    if "name-input" in e2e or "nickname" in e2e:
        return True
    if re.fullmatch(r"(?:name|tên|nickname|biệt\s*danh)", ph) or re.fullmatch(
        r"(?:name|tên|nickname|biệt\s*danh)", aria
    ):
        return True
    if any(k in row_text for k in ("nickname", "biệt danh", "7 days", "7 ngày")):
        return True
    if re.search(r"\b(?:name|tên)\b", row_text):
        return True
    return False


def _node_to_meta(node: dict[str, str]) -> dict[str, str]:
    return {
        "e2e": "",
        "name": "",
        "id": node.get("id", ""),
        "placeholder": node.get("desc", ""),
        "aria_label": node.get("desc", ""),
        "value": node.get("text", ""),
        "row_text": f"{node.get('text', '')}\n{node.get('desc', '')}".strip(),
    }


def find_profile_row_tap_target(
    nodes: list[dict[str, str]],
    label_pattern: re.Pattern[str],
    *,
    screen_w: int,
    screen_h: int,
    exclude_username: bool = False,
    known_handle: str = "",
) -> tuple[dict[str, str] | None, tuple[int, int] | None]:
    """Tìm mũi tên '>' bên phải hàng (Name / Bio) trên Edit profile để bấm chính xác."""
    label_node = None
    for n in nodes:
        if n.get("enabled") == "false":
            continue
        txt = (n.get("text") or "").strip()
        desc = (n.get("desc") or "").strip()
        if not (txt or desc):
            continue
        if exclude_username and _is_username_field_meta(_node_to_meta(n), known_handle):
            continue
        if label_pattern.fullmatch(txt) or label_pattern.fullmatch(desc):
            label_node = n
            break

    if label_node is None:
        return None, None

    l_rect = parse_bounds(label_node.get("bounds", ""))
    if l_rect is None:
        return label_node, None

    lx1, ly1, lx2, ly2 = l_rect
    cy = (ly1 + ly2) // 2
    row_tol = max(36, int((ly2 - ly1) * 1.1))

    # Bảo vệ: nếu exclude_username, không cho phép bấm nhầm vào hàng Username bên dưới
    if exclude_username:
        for un_node in nodes:
            u_txt = (un_node.get("text") or "").strip()
            if re.fullmatch(r"(?:username|tên\s*người\s*dùng)", u_txt, re.I):
                u_rect = parse_bounds(un_node.get("bounds", ""))
                if u_rect and abs(((u_rect[1] + u_rect[3]) // 2) - cy) <= row_tol:
                    return None, None

    right_candidates: list[tuple[int, dict[str, str]]] = []
    for n in nodes:
        if n is label_node or n.get("enabled") == "false":
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect:
            continue
        x1, y1, x2, y2 = rect
        n_cy = (y1 + y2) // 2
        if abs(n_cy - cy) > row_tol or x1 < lx2 - 10:
            continue
        if (y2 - y1) > int(screen_h * 0.20):
            continue
        if exclude_username and re.search(r"\b(?:username|tên\s*người\s*dùng)\b", f"{n.get('text','')} {n.get('desc','')}", re.I):
            continue
        right_candidates.append((x2, n))

    if right_candidates:
        max_x2, rightmost = max(right_candidates, key=lambda item: item[0])
        if max_x2 >= int(screen_w * 0.70):
            return rightmost, None

    return None, (int(screen_w * 0.94), cy)


def _clear_and_input_text(
    session,
    edit_node: dict[str, str],
    new_text: str,
    sub_nodes: list[dict[str, str]],
) -> None:
    """Xóa sạch giá trị cũ (nút xóa nếu có + clear_text/Backspace) rồi nhập văn bản mới."""
    session.tap_node(edit_node)
    time.sleep(0.4)

    e_rect = parse_bounds(edit_node.get("bounds", ""))
    if e_rect is not None:
        e_cy = (e_rect[1] + e_rect[3]) // 2
        for n in sub_nodes:
            if n is edit_node or n.get("enabled") == "false" or "EditText" in n.get("cls", ""):
                continue
            combined = f"{n.get('id', '')} {n.get('desc', '')} {n.get('text', '')}".lower()
            if any(k in combined for k in ("clear", "delete", "btn_clear", "iv_clear", "close")) or (n.get("text") or "").strip() in ("✕", "×", "x"):
                c_rect = parse_bounds(n.get("bounds", ""))
                if c_rect and abs(((c_rect[1] + c_rect[3]) // 2) - e_cy) <= 60 and c_rect[0] >= e_rect[0]:
                    session.tap_node(n)
                    time.sleep(0.4)
                    break

    old_len = len((edit_node.get("text") or "").strip())
    u2_dev = session.connect_u2()
    if u2_dev is not None:
        try:
            u2_dev.clear_text()
            time.sleep(0.25)
        except Exception:
            pass
    if old_len > 0:
        session.keyevent(123)  # KEYCODE_MOVE_END
        for _ in range(min(80, old_len + 8)):
            session.keyevent(67)  # KEYCODE_DEL

    session.input_text(new_text, node=edit_node, clear=False)


def find_top_right_save_button(
    nodes: list[dict[str, str]],
    screen_w: int,
    screen_h: int,
    *,
    strict: bool = False,
) -> dict[str, str] | None:
    """Tìm nút 'Save / Lưu' ở góc trên bên phải màn hình chỉnh sửa Name / Bio."""
    save_re = re.compile(r"^(?:save|lưu)$", re.IGNORECASE)
    for n in reversed(nodes):
        if n.get("enabled") == "false" or "EditText" in n.get("cls", ""):
            continue
        label = (n.get("text") or "").strip() or (n.get("desc") or "").strip()
        if not save_re.fullmatch(label):
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if rect and rect[1] < screen_h * 0.18 and rect[2] > screen_w * 0.65:
            return n
    if strict:
        return None
    btn = find_node(nodes, save_re, prefer_topmost=True)
    if btn is not None and "EditText" not in btn.get("cls", ""):
        return btn
    return None


def find_top_left_back_button(
    nodes: list[dict[str, str]],
    screen_w: int,
    screen_h: int,
) -> tuple[dict[str, str] | None, tuple[int, int]]:
    """Tìm nút mũi tên quay lại '<-' ở góc trên bên trái màn hình."""
    back_kw = re.compile(r"back|navigate\s*up|return|quay\s*lại|trở\s*về", re.IGNORECASE)
    for n in reversed(nodes):
        if n.get("enabled") == "false" or "TextView" in n.get("cls", "") and not (n.get("desc") or "").strip():
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[2] > screen_w * 0.28 or rect[1] >= screen_h * 0.16 or rect[3] > screen_h * 0.22:
            continue
        combined = f"{n.get('id', '')} {n.get('desc', '')} {n.get('text', '')}".strip()
        if back_kw.search(combined):
            return n, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    for n in nodes:
        if n.get("enabled") == "false":
            continue
        cls = n.get("cls", "")
        if "TextView" in cls:
            continue
        rect = parse_bounds(n.get("bounds", ""))
        if not rect or rect[2] > screen_w * 0.25 or rect[1] >= screen_h * 0.16 or rect[3] > screen_h * 0.22:
            continue
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        if 20 <= w <= screen_w * 0.20 and 20 <= h <= screen_h * 0.12:
            if n.get("clickable") == "true" or "ImageView" in cls or "ImageButton" in cls:
                return n, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2)

    return None, (int(screen_w * 0.08), int(screen_h * 0.07))


def return_to_studio_home(ctx: ActionContext, session) -> None:
    """Nhấn mũi tên quay lại bên trái để thoát Edit profile / Profile về trang chủ TikTok Studio."""
    for _ in range(5):
        nodes = session.dump_nodes()
        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))

        # Kiểm tra đã về tới thanh điều hướng chính của TikTok Studio (Home / Manage ở đáy) chưa
        has_upload = find_node(nodes, re.compile(r"^(?:upload|tải\s*lên)$", re.I)) is not None
        home_tab = None
        for n in nodes:
            if n.get("enabled") == "false":
                continue
            label = (n.get("text") or "").strip() or (n.get("desc") or "").strip()
            if re.fullmatch(r"(?:home|trang\s*chủ)", label, re.I):
                rect = parse_bounds(n.get("bounds", ""))
                if rect and rect[1] >= sh * 0.85:
                    home_tab = n
                    break

        if has_upload or (home_tab is not None and not _is_on_manage_screen(nodes, sh)):
            return

        if home_tab is not None and _is_on_manage_screen(nodes, sh):
            session.tap_node(home_tab)
            ctx.human_pause("Đã bấm tab Home quay lại trang chủ TikTok Studio")
            return

        back_node, back_xy = find_top_left_back_button(nodes, sw, sh)
        if back_node is not None:
            session.tap_node(back_node)
        else:
            session.tap(back_xy[0], back_xy[1])
        ctx.human_pause("Đã nhấn mũi tên quay lại ở góc trên bên trái")


def _save_android_subscreen(ctx: ActionContext, session, action_desc: str) -> bool:
    saved = False
    for _ in range(4):
        nodes = session.dump_nodes()
        if _is_on_edit_profile_screen(nodes):
            return saved
        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
        confirm = find_top_right_save_button(nodes, sw, sh)
        if confirm is None:
            confirm = find_node(
                nodes,
                re.compile(r"^(?:confirm|set|save|xác\s*nhận|đặt|lưu)$", re.I),
                prefer_topmost=True,
            )
        if confirm is not None and "EditText" not in confirm.get("cls", "") and session.tap_node(confirm):
            saved = True
            ctx.human_pause(action_desc)
        if _is_on_edit_profile_screen(session.dump_nodes()):
            return saved
        time.sleep(0.8)
    return False


def _find_display_name_input(
    nodes: list[dict[str, str]], screen_w: int, screen_h: int
) -> dict[str, str] | None:
    title_pattern = re.compile(r"^(?:name|tên|nickname|biệt\s*danh)$", re.I)
    for title in find_all_nodes(nodes, title_pattern):
        rect = parse_bounds(title.get("bounds", ""))
        if (
            rect
            and "EditText" not in title.get("cls", "")
            and rect[1] <= screen_h * 0.12
            and screen_w * 0.30 <= (rect[0] + rect[2]) / 2 <= screen_w * 0.70
        ):
            break
    else:
        return None

    fields = find_all_nodes(nodes, re.compile(r".*"), cls_contains="EditText")
    if len(fields) == 1:
        field = fields[0]
        # Giá trị hiện tại của Name có thể giống Username, kể cả trong mô tả trợ năng.
        username_id = re.search(r"user_?name|unique_?id|tiktok_?id", field.get("id") or "", re.I)
        username_label = re.fullmatch(
            r"user\s*name|tiktok\s*id|tên\s+người\s+dùng", (field.get("desc") or "").strip(), re.I
        )
        if not username_id and not username_label:
            return field
    return None


def _update_display_name(ctx: ActionContext, session, chosen_name: str = "") -> None:
    nodes = session.dump_nodes()
    sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
    field = _find_display_name_input(nodes, sw, sh)
    if field is None:
        raise AutopostStepError("Không xác nhận được màn hình chỉnh Name sau khi nhấn mũi tên.")

    old_name = (field.get("text") or "").strip()
    already_matches = old_name == chosen_name
    empty_counter = re.compile(r"^0\s*/\s*30$")

    if already_matches:
        cancel = find_node(nodes, re.compile(r"^(?:cancel|hủy)$", re.I))
        if cancel is None or not session.tap_node(cancel):
            raise AutopostStepError("Tên hiện tại đã trùng tên được chọn nhưng không đóng được màn hình Name.")
        ctx.human_pause("Tên hiển thị đã trùng tên được chọn")
    elif old_name and find_node(nodes, empty_counter) is None:
        bounds = parse_bounds(field.get("bounds", ""))
        if bounds is None:
            raise AutopostStepError("Không xác định được vị trí ô Name để nhấn dấu ×.")
        clear_pattern = re.compile(r"(?:clear|delete|remove|erase|xóa|^[×✕x]$)", re.I)
        for node in nodes:
            rect = parse_bounds(node.get("bounds", ""))
            if not rect or node.get("enabled") == "false" or "EditText" in node.get("cls", ""):
                continue
            center_y = (rect[1] + rect[3]) / 2
            if rect[0] < sw * 0.7 or not bounds[1] <= center_y <= bounds[3]:
                continue
            if any(clear_pattern.search(node.get(key) or "") for key in ("text", "desc", "id")) and session.tap_node(node):
                break
        else:
            session.tap(int(sw * 0.94), (bounds[1] + bounds[3]) // 2)
        ctx.human_pause("Đã nhấn dấu × để xóa tên cũ")
        for _ in range(4):
            ctx.check_cancelled()
            nodes = session.dump_nodes()
            field = _find_display_name_input(nodes, sw, sh)
            if field is not None:
                break
            time.sleep(0.5)
        else:
            capture_step_screenshot(ctx, "06_name_input_missing")
            raise AutopostStepError("Không còn nhận diện được màn hình Name sau khi nhấn dấu ×.")

    if not already_matches:
        if not chosen_name:
            chosen_name = generate_vietnamese_name()
            while chosen_name == old_name:
                chosen_name = generate_vietnamese_name()

        ctx.check_cancelled()
        clear_with_keyboard = bool((field.get("text") or "").strip()) and find_node(nodes, empty_counter) is None
        if clear_with_keyboard:
            ctx.progress("Ô Name còn nội dung sau khi nhấn dấu ×, đang thay trực tiếp bằng tên mới.")
        session.input_text(chosen_name, node=field, clear=clear_with_keyboard)
        ctx.human_pause(f"Đã nhập tên mới '{chosen_name}', chuẩn bị nhấn Save")
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        field = _find_display_name_input(nodes, sw, sh)
        if field is None or (field.get("text") or "").strip() != chosen_name:
            capture_step_screenshot(ctx, "06_name_input_mismatch")
            raise AutopostStepError("Không xác nhận được tên mới trong ô Name.")
        ctx.emit_stage("06_name_save", "Đang lưu tên mới và chờ hộp thoại xác nhận.")
        save = find_top_right_save_button(nodes, sw, sh, strict=True)
        if save is None or not session.tap_node(save):
            raise AutopostStepError("Không tìm thấy nút Save đang bật ở góc trên bên phải màn hình Name.")
        ctx.progress("Đã nhấn Save góc trên bên phải để lưu tên mới.")

    nickname_dialog = re.compile(r"^(?:set\s+nickname|đặt\s+biệt\s+danh)\s*[?？]?$", re.I)
    confirm_label = re.compile(r"^(?:confirm|xác\s*nhận)$", re.I)
    confirmation_opened = False
    confirmed = False
    for _ in range(16):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        if not already_matches and find_node(nodes, nickname_dialog) is not None:
            if not confirmation_opened:
                ctx.emit_stage("06_name_confirm", "Đang xác nhận tên mới trong hộp thoại Set nickname.")
                confirmation_opened = True
            button = find_node(nodes, confirm_label, prefer_topmost=True)
            if not confirmed and button is not None and session.tap_node(button):
                confirmed = True
                ctx.progress("Đã nhấn Confirm trên hộp thoại Set nickname.")
        elif _is_on_edit_profile_screen(nodes):
            result = {"completed_stage": "06_name", "note": "Đã kiểm tra tên hiển thị hiện tại."}
            if not already_matches:
                ctx.new_display_name = chosen_name
                ctx.name_updated = True
                result.update(display_name=chosen_name, note="Đã lưu tên hiển thị mới.")
            ctx.emit_fields(result)
            return
        time.sleep(0.5)
    capture_step_screenshot(ctx, "06_name_confirmation_pending")
    raise AutopostStepError("Chưa quay lại Edit profile sau khi xử lý tên hiển thị.")


def _open_bio_editor(ctx: ActionContext, session) -> None:
    add_bio = re.compile(r"^(?:add\s+(?:a\s+)?bio|thêm\s+tiểu\s*sử)$", re.I)
    bio_row = re.compile(
        r"^(?:bio|tiểu\s*sử)(?:\s*[:,-]?\s+(?:add\s+(?:a\s+)?bio|thêm\s+tiểu\s*sử))?$",
        re.I,
    )

    for _ in range(16):
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        if _is_on_edit_profile_screen(nodes):
            placeholder = find_node(nodes, add_bio, prefer_topmost=True, enabled_only=False)
            if placeholder is not None and session.tap_node(placeholder):
                return

            row = find_node(nodes, bio_row, enabled_only=False)
            bounds = parse_bounds(row.get("bounds", "")) if row is not None else None
            if bounds is not None:
                sw, _ = get_screen_size(nodes, getattr(session, "device_spec", None))
                # Một số màn hình chỉ trả nhãn Bio trong cây UI, còn chữ mờ nằm bên phải.
                session.tap(int(sw * 0.82), (bounds[1] + bounds[3]) // 2)
                return
        time.sleep(1.0)

    capture_step_screenshot(ctx, "06_bio_row_missing")
    raise AutopostStepError("Không thấy dòng Bio hoặc Add a bio sau khi chờ màn hình Edit profile hiển thị.")


def run(ctx: ActionContext) -> ActionContext:
    """Đổi Tên (mũi tên '>' Name -> xóa cũ -> nhập mới -> Save) & Bio (Add a bio -> Save) -> quay lại Studio Home."""
    ctx.check_cancelled()
    if not ctx.logged_in:
        raise AutopostStepError("Tài khoản chưa đăng nhập nên không thể đổi Tên và Tiểu sử.")
    session = ctx.mumu_session
    if session is None:
        raise AutopostStepError("Phiên MuMuPlayer không còn hoạt động.")
    if not ctx.enable_setup_profile or (not ctx.enable_change_name and not ctx.enable_change_bio):
        ctx.progress("Đang chọn giữ nguyên Profile hiện tại -> bỏ qua đổi Tên & Tiểu sử (bước 06).")
        return ctx

    ctx.emit_stage(ACTION_NAME, "Đang đổi Tên Việt Nam (không chỉnh Username) & Tiểu sử trên MuMuPlayer")
    open_android_edit_profile(ctx, session)
    known_handle = ctx.detected_username or ctx.account.clean_handle

    # 1. Đổi Tên hiển thị: chờ random -> bấm '>' bên phải dòng Name -> chờ random -> xóa tên cũ -> nhập tên mới -> Save
    if ctx.enable_change_name:
        ctx.emit_stage("06_name", "Đang mở và nhập tên hiển thị.")
        chosen_name = ctx.custom_display_name.strip()[:30]
        ctx.human_pause("Chờ trước khi nhấn mũi tên '>' bên phải dòng Name")
        nodes = session.dump_nodes()
        sw, sh = get_screen_size(nodes, getattr(session, "device_spec", None))
        name_target, name_xy = find_profile_row_tap_target(
            nodes,
            re.compile(r"^(?:name|tên|nickname|biệt\s*danh|add\s+name|thêm\s+tên)$", re.I),
            screen_w=sw,
            screen_h=sh,
            exclude_username=True,
            known_handle=known_handle,
        )

        if name_target is None and name_xy is None:
            capture_step_screenshot(ctx, "06_name_row_missing")
            warn = "Không tìm thấy dòng 'Name / Tên' riêng biệt -> giữ nguyên Tên & tuyệt đối không chỉnh Username."
            ctx.notes.append(warn)
            ctx.emit_fields({"note": warn})
            ctx.progress(f"⚠️ {warn}")
        else:
            if name_target is not None:
                session.tap_node(name_target)
            else:
                assert name_xy is not None
                session.tap(name_xy[0], name_xy[1])
            ctx.human_pause("Đã nhấn vào mũi tên '>' bên phải của Name")
            _update_display_name(ctx, session, chosen_name)

    # 2. Đổi Tiểu sử (Bio): chờ random -> bấm 'Add a bio' / '>' -> nhập bio -> Save
    if ctx.enable_change_bio:
        ctx.emit_stage("06_bio", "Đang mở và nhập tiểu sử.")
        chosen_bio = (ctx.custom_bio.strip() or pick_random_bio(ctx.bios_file))[:80]
        ctx.human_pause("Chờ trước khi nhấn vào 'Add a bio'")
        _open_bio_editor(ctx, session)
        ctx.human_pause("Đã nhấn vào 'Add a bio'")
        sub_nodes = session.dump_nodes()
        edits = find_all_nodes(sub_nodes, re.compile(r".*"), cls_contains="EditText")
        if not edits:
            capture_step_screenshot(ctx, "06_bio_input_missing")
            raise AutopostStepError("Không tìm thấy ô nhập tiểu sử sau khi mở Add a bio.")

        ctx.progress(f"Đang nhập Tiểu sử mới: '{chosen_bio}'")
        _clear_and_input_text(session, edits[0], chosen_bio, sub_nodes)
        ctx.human_pause("Đã nhập Tiểu sử mới, chuẩn bị nhấn Save")
        ctx.emit_stage("06_bio_save", "Đang lưu tiểu sử mới.")
        if not _save_android_subscreen(ctx, session, "Đã nhấn Save góc trên bên phải để lưu Tiểu sử mới"):
            capture_step_screenshot(ctx, "06_bio_save_pending")
            raise AutopostStepError("Chưa xác nhận lưu tiểu sử mới.")
        ctx.new_bio = chosen_bio
        ctx.bio_updated = True
        ctx.emit_fields({"bio": chosen_bio, "completed_stage": "06_bio", "note": "Đã lưu tiểu sử mới."})

    capture_step_screenshot(ctx, "06_profile_saved")
    ctx.emit_stage("06_ket_thuc_ho_so", "Đang quay lại trang chủ TikTok Studio sau khi chỉnh hồ sơ.")
    ctx.human_pause("Đã hoàn tất đổi Profile, chuẩn bị nhấn mũi tên quay lại trang chủ TikTok Studio")
    return_to_studio_home(ctx, session)

    ctx.progress(
        f"Hoàn tất bước Profile (Tên: {ctx.new_display_name or 'giữ nguyên'} | Tiểu sử: {ctx.new_bio or 'giữ nguyên'})!"
    )
    return ctx
