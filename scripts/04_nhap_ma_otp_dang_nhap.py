"""Hành động 04: Nhập mã xác minh 6 số vào app TikTok Studio / TikTok trên MuMuPlayer để hoàn tất đăng nhập."""

from __future__ import annotations

from datetime import datetime
import importlib
from io import BytesIO
import re
from subprocess import TimeoutExpired
import time

from PIL import Image, ImageChops

from autopost.browser.mumu_engine import (
    MuMuDeviceSession,
    MuMuEngineError,
    all_nodes_text,
    find_all_nodes,
    find_node,
    parse_bounds,
)
from scripts.context import ActionContext, AutopostStepError, MuMuBlankScreenError, capture_step_screenshot

ACTION_NAME = "04_nhap_ma_otp_dang_nhap"
BLANK_SCREEN_WAIT = 30.0

_login_mod = importlib.import_module("scripts.02_vao_tiktok_va_dang_nhap")
_is_logged_in_screen = _login_mod._is_logged_in_screen
_dismiss_common_popups = _login_mod._dismiss_common_popups
_CAPTCHA_RE = _login_mod._CAPTCHA_RE
extract_topmost_login_layer = _login_mod.extract_topmost_login_layer
is_otp_input_screen = _login_mod.is_otp_input_screen


def find_otp_input_target(
    nodes: list[dict[str, str]],
) -> tuple[dict[str, str] | None, tuple[int, int] | None]:
    """Tìm ô nhập OTP 6 số (EditText hoặc tọa độ ô đầu tiên giữa dòng mô tả và nút Resend code)."""
    active_nodes = extract_topmost_login_layer(nodes)
    if not is_otp_input_screen(active_nodes):
        return None, None
    otp_edit = find_node(
        active_nodes,
        re.compile(r"code|mã|otp|digit|chữ\s*số|verification", re.I),
        cls_contains="EditText",
        prefer_topmost=True,
    )
    if otp_edit is None:
        edits = [
            e
            for e in find_all_nodes(active_nodes, re.compile(r".*"), cls_contains="EditText")
            if not re.search(
                r"birth(?:day|date)|ngày\s*sinh|email|username|tên\s*người\s*dùng",
                f"{e.get('text','')} {e.get('desc','')} {e.get('id','')}",
                re.I,
            )
        ]
        if edits:
            otp_edit = edits[-1]
    if otp_edit is not None:
        return otp_edit, None

    # 6 ô custom View (như ảnh Verify email): tính tọa độ tâm ô đầu tiên nằm giữa dòng mô tả và Resend code
    desc_node = find_node(
        active_nodes,
        re.compile(r"code\s+sent\s+to|use\s+the\s+link\s+or\s+enter\s+the\s+code|enter\s+(?:the\s*)?6[- ]digit\s*code|nhập\s+mã", re.I),
        prefer_topmost=True,
    )
    resend_node = find_node(
        active_nodes,
        re.compile(r"resend\s+code|gửi\s+lại\s+mã", re.I),
        prefer_topmost=True,
    )
    desc_rect = parse_bounds(desc_node.get("bounds", "")) if desc_node else None
    resend_rect = parse_bounds(resend_node.get("bounds", "")) if resend_node else None
    if desc_rect is not None and resend_rect is not None and resend_rect[1] > desc_rect[3]:
        x = int(desc_rect[0] + (desc_rect[2] - desc_rect[0]) * 0.16)
        y = int((desc_rect[3] + resend_rect[1]) * 0.5)
        return None, (x, y)
    if desc_rect is not None:
        x = int(desc_rect[0] + (desc_rect[2] - desc_rect[0]) * 0.16)
        y = int(desc_rect[3] + 85)
        return None, (x, y)
    return None, None


def _abort_otp(ctx: ActionContext, message: str) -> None:
    ctx.progress(message)
    raise AutopostStepError(message)


def _blank_screen_color(session: MuMuDeviceSession) -> str:
    try:
        png = session.controller._adb_bytes(session.serial, "exec-out", "screencap", "-p", timeout=5)
        with Image.open(BytesIO(png)) as image:
            width, height = image.size
            content = image.crop((0, height // 25, width, height - height // 25))
            red, green, blue = content.convert("RGB").resize((90, 160), Image.Resampling.BOX).split()
            darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
            min_pixels = darkest.width * darkest.height * 0.999
            if sum(darkest.histogram()[248:]) >= min_pixels:
                return "trắng"
            brightest = ImageChops.lighter(ImageChops.lighter(red, green), blue)
            if sum(brightest.histogram()[:25]) >= min_pixels:
                return "đen"
    except (OSError, ValueError, TypeError, TimeoutExpired, MuMuEngineError):
        pass
    return ""


def run(ctx: ActionContext) -> ActionContext:
    """Điền mã xác minh 6 chữ số vào MuMuPlayer và chờ đăng nhập thành công."""
    ctx.check_cancelled()
    if ctx.logged_in or not ctx.needs_email_otp:
        return ctx
    clean_code = (ctx.otp_code or "").strip()
    if not re.fullmatch(r"[0-9]{6}", clean_code):
        raise AutopostStepError("Bước 03 chưa trả về mã OTP hợp lệ gồm 6 chữ số.")

    session = ctx.mumu_session
    if session is None:
        raise AutopostStepError("Phiên MuMuPlayer không còn hoạt động.")

    expected_package = session.active_package or session.studio_package or session.tiktok_package

    def abort_if_native_crash() -> None:
        if ctx.otp_app_pid and session.app_pid_had_native_crash(expected_package, ctx.otp_app_pid):
            capture_step_screenshot(ctx, "04_otp_native_crash")
            _abort_otp(ctx, "TikTok Studio bị crash native trên MuMu trong phiên xác minh OTP. Android báo APP CRASH(NATIVE).")

    def require_foreground() -> None:
        ctx.check_cancelled()
        package = session.foreground_package()
        if not expected_package or package != expected_package:
            abort_if_native_crash()
            _abort_otp(
                ctx,
                f"Dừng nhập OTP: ứng dụng đang hiển thị là {package or 'không xác định'}, "
                f"cần {expected_package or 'TikTok Studio hoặc TikTok'}.",
            )

    ctx.emit_stage(ACTION_NAME, "Đang kiểm tra màn hình xác minh OTP trên MuMuPlayer")
    nodes = session.dump_nodes()
    require_foreground()
    otp_edit, tap_coords = find_otp_input_target(nodes)
    if otp_edit is None and tap_coords is None:
        abort_if_native_crash()
        _abort_otp(ctx, "Dừng nhập OTP: không tìm thấy ô nhập mã trên màn hình xác minh email.")

    if otp_edit is not None:
        if not session.tap_node(otp_edit):
            _abort_otp(ctx, "Dừng nhập OTP: không xác định được tọa độ ô nhập mã.")
    elif tap_coords is not None:
        session.tap(*tap_coords)
    time.sleep(0.6)
    if not is_otp_input_screen(session.dump_nodes()):
        require_foreground()
        _abort_otp(ctx, "Dừng nhập OTP: màn hình xác minh email đã biến mất sau khi chạm ô nhập mã.")

    # Gửi từng phím số để hỗ trợ cả màn hình dùng sáu ô OTP riêng.
    for digit in clean_code:
        require_foreground()
        session.keyevent(7 + int(digit))
        time.sleep(0.15)

    capture_step_screenshot(ctx, "04_otp_entered")
    ctx.human_pause("Đã gửi sáu phím số vào màn hình OTP")

    # Bấm Next / Verify / Log in nếu TikTok chưa tự chuyển trang
    nodes_after = extract_topmost_login_layer(session.dump_nodes())
    if not _is_logged_in_screen(nodes_after):
        next_btn = find_node(
            nodes_after,
            re.compile(r"^(?:next|submit|verify|confirm|continue|log\s*in|tiếp(?:\s+theo)?|xác\s+nhận|đăng\s+nhập)$", re.I),
            prefer_topmost=True,
        )
        if next_btn is not None and "EditText" not in next_btn.get("cls", ""):
            require_foreground()
            session.tap_node(next_btn)
            ctx.human_pause("Đã bấm nút xác nhận mã OTP")

    password_filled_after_otp = False
    deadline = time.monotonic() + ctx.captcha_wait_timeout
    captcha_notified = False
    blank_since = None
    while blank_since is not None or time.monotonic() < deadline:
        ctx.check_cancelled()
        color = _blank_screen_color(session) if session.foreground_package() == expected_package else ""
        if color:
            now = time.monotonic()
            if blank_since is None:
                blank_since = now
                ctx.progress(f"Phát hiện màn hình {color} sau OTP. Chờ 30 giây để kiểm tra lại.")
            elif now - blank_since >= BLANK_SCREEN_WAIT:
                capture_step_screenshot(ctx, "04_otp_blank_screen")
                ctx.check_cancelled()
                raise MuMuBlankScreenError(f"Màn hình MuMu vẫn {color} sau 30 giây ở bước xác minh OTP.")
            ctx.sleep_fn(min(2.0, BLANK_SCREEN_WAIT - (now - blank_since)))
            continue
        blank_since = None
        raw_nodes = session.dump_nodes()
        cur_nodes = extract_topmost_login_layer(raw_nodes)
        screen_txt = all_nodes_text(cur_nodes)

        if _is_logged_in_screen(cur_nodes):
            ctx.logged_in = True
            ctx.last_login_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ctx.emit_fields({"last_login_at": ctx.last_login_at})
            capture_step_screenshot(ctx, "04_otp_login_ok")
            ctx.progress(f"Đã xác minh mã OTP thành công và đăng nhập vào {ctx.account.email} trên MuMuPlayer!")
            return ctx

        if _CAPTCHA_RE.search(screen_txt):
            if not captcha_notified:
                ctx.progress("⚠️ Phát hiện CAPTCHA sau khi nhập OTP — vui lòng hoàn tất trên cửa sổ MuMuPlayer...")
                captcha_notified = True
            time.sleep(2.0)
            continue

        # Nếu sau khi xác minh OTP TikTok Studio hỏi thêm mật khẩu tài khoản -> điền tự động
        if not password_filled_after_otp and ctx.account.password:
            pwd_edit = next(
                (
                    e
                    for e in reversed(find_all_nodes(cur_nodes, re.compile(r".*"), cls_contains="EditText"))
                    if e.get("password") == "true"
                    or re.search(r"password|mật\s*khẩu", f"{e.get('text','')} {e.get('desc','')}", re.I)
                ),
                None,
            )
            if pwd_edit is not None:
                ctx.progress("TikTok yêu cầu nhập mật khẩu sau OTP -> đang điền mật khẩu...")
                session.input_text(ctx.account.password, node=pwd_edit, clear=True)
                password_filled_after_otp = True
                ctx.human_pause("Đã nhập xong Mật khẩu sau OTP")
                nodes_p = extract_topmost_login_layer(session.dump_nodes())
                submit_p = find_node(
                    nodes_p,
                    re.compile(r"^(?:log\s*in|đăng\s*nhập|continue|next|tiếp\s*tục)$", re.I),
                    prefer_topmost=True,
                )
                if submit_p is not None and "EditText" not in submit_p.get("cls", ""):
                    session.tap_node(submit_p)
                    ctx.human_pause("Đã bấm Đăng nhập sau khi nhập Mật khẩu")
                continue

        if _dismiss_common_popups(session, cur_nodes, allow_welcome=True):
            ctx.human_pause("Đã đóng hộp thoại sau khi đăng nhập")
            continue

        time.sleep(1.5)

    capture_step_screenshot(ctx, "04_otp_login_timeout")
    abort_if_native_crash()
    raise AutopostStepError("Đã nhập mã OTP nhưng chưa vào được màn hình chính TikTok Studio trên MuMuPlayer.")
