"""Hành động 02: Mở app TikTok Studio (hoặc TikTok) trên MuMuPlayer, đăng nhập bằng Email + Mật khẩu & phát hiện yêu cầu mã OTP."""

from __future__ import annotations

from datetime import datetime
import re
import time

from autopost.browser.mumu_engine import all_nodes_text, find_all_nodes, find_node
from scripts.context import ActionContext, AutopostStepError, capture_step_screenshot

ACTION_NAME = "02_vao_tiktok_va_dang_nhap"

_SYSTEM_PERMISSION_RE = re.compile(
    r"^(?:allow(?:\s+all|\s+access\s+to\s+all(?:\s+photos)?)?|while using the app|only this time|"
    r"cho phép(?:\s+tất\s+cả|\s+truy\s+cập\s+tất\s+cả(?:\s+ảnh)?)?|"
    r"trong khi dùng ứng dụng|chỉ lần này)$",
    re.IGNORECASE,
)
_WELCOME_POPUP_RE = re.compile(
    r"^(?:agree and continue|accept all|đồng ý và tiếp tục|chấp nhận|"
    r"skip|bỏ qua|got it|đã hiểu|not now|để sau|ok)$",
    re.IGNORECASE,
)
_LOGGED_IN_NAV_RE = re.compile(
    r"^(?:home|trang chủ|analytics|phân tích|posts|bài viết|tools|công cụ|"
    r"create|tạo|upload|tải lên|profile|hồ sơ|inbox|hộp thư|edit profile|sửa hồ sơ)$",
    re.IGNORECASE,
)
_CAPTCHA_RE = re.compile(
    r"drag\s+the\s+puzzle|verify\s+to\s+continue|select\s+2\s+objects|"
    r"kéo\s+thanh\s+trượt|kéo\s+mảnh\s+ghép|xác\s+minh\s+để\s+tiếp\s+tục",
    re.IGNORECASE,
)
_FATAL_LOGIN_ERR_RE = re.compile(
    r"incorrect\s+account\s+or\s+password|wrong\s+password|account\s+doesn't\s+exist|"
    r"currently\s+suspended|maximum\s+number\s+of\s+attempts|"
    r"sai\s+tài\s+khoản\s+hoặc\s+mật\s+khẩu|mật\s+khẩu\s+không\s+đúng|"
    r"tài\s+khoản\s+không\s+tồn\s+tại|quá\s+nhiều\s+lần\s+thử",
    re.IGNORECASE,
)
_OTP_INPUT_READY_RE = re.compile(
    r"verify\s+email|use\s+the\s+link\s+or\s+enter\s+the\s+code|enter\s+(?:the\s*)?(?:6[- ]digit\s*)?code|"
    r"code\s+sent\s+to|resend\s+code|nhập\s+mã\s*(?:gồm\s*)?6\s*chữ\s*số|gửi\s+lại\s+mã|xác\s+minh\s+email",
    re.IGNORECASE,
)
_OTP_SCREEN_RE = re.compile(
    r"verify\s+email|use\s+the\s+link\s+or\s+enter\s+the\s+code|code\s+sent\s+to|resend\s+code|"
    r"enter\s*(?:the\s*)?6[- ]digit\s*code|verification\s+code|verify\s+your\s+(?:identity|email)|"
    r"2[- ]step\s+verification|two[- ]step\s+verification|suspicious\s+login|unrecognized\s+device|"
    r"nhập\s+mã\s*(?:gồm\s*)?6\s*chữ\s*số|mã\s+xác\s+minh|xác\s+minh\s+(?:danh\s+tính|email|2\s*bước)|"
    r"gửi\s+lại\s+mã|chọn\s+phương\s+thức\s+xác\s+minh|thiết\s+bị\s+lạ",
    re.IGNORECASE,
)
_BIRTHDATE_SIGNUP_RE = re.compile(
    r"when['’]?s\s+your\s+birth(?:day|date)|your\s+birth(?:day|date)|enter\s+your\s+birth(?:day|date)|"
    r"ngày\s+sinh\s+của\s+bạn|nhập\s+ngày\s+sinh|"
    r"already\s+have\s+an\s+account|đã\s+có\s+tài\s+khoản|"
    r"sign\s*up\s+for\s+tiktok|đăng\s*ký\s+tiktok",
    re.IGNORECASE,
)
_PHONE_TAB_HINT_RE = re.compile(
    r"phone\s+number|số\s+điện\s+thoại|send\s+code|gửi\s+mã|\+\s*84|\+\s*1\b",
    re.IGNORECASE,
)
_EMAIL_LOGIN_CUE_RE = re.compile(
    r"email|username|tên\s*người\s*dùng|password|mật\s*khẩu|log\s*in|đăng\s*nhập",
    re.IGNORECASE,
)


_POPUP_LOGIN_OVERLAY_RE = re.compile(
    r"log\s*in\s+to\s+tiktok|đăng\s*nhập\s+vào\s+tiktok|"
    r"use\s+phone\s*/\s*email\s*/\s*username|use\s+phone\s+or\s+email|phone\s*/\s*email\s*/\s*username|"
    r"sử\s+dụng\s+số\s+điện\s+thoại.*email|đăng\s+nhập\s+bằng\s+email|"
    r"continue\s+with\s+(?:facebook|google)|don['’]?t\s+have\s+an\s+account",
    re.IGNORECASE,
)
_FORM_LAYER_MARKER_RE = re.compile(
    r"^(?:email\s*/\s*username|email\s*/\s*tên\s*người\s*dùng|email\s*hoặc\s*tên\s*người\s*dùng)$|"
    r"log\s*in\s+with\s+password|đăng\s+nhập\s+bằng\s+mật\s+khẩu|use\s+password",
    re.IGNORECASE,
)
_EMAIL_EDIT_HINT_RE = re.compile(
    r"email|username|tên\s*người\s*dùng|phone\s*number|số\s*điện\s*thoại|password|mật\s*khẩu",
    re.IGNORECASE,
)


def _node_label(node: dict[str, str]) -> str:
    return f"{node.get('text', '')} {node.get('desc', '')}".strip()


def extract_topmost_login_layer(nodes: list[dict[str, str]]) -> list[dict[str, str]]:
    """Tách layer hiển thị trên cùng (topmost overlay) khi UIAutomator dump lẫn cả layer chìm phía dưới."""
    if not nodes:
        return nodes

    otp_indices: list[int] = []
    form_indices: list[int] = []
    popup_indices: list[int] = []
    popup_title_indices: list[int] = []
    birthdate_indices: list[int] = []

    for idx, n in enumerate(nodes):
        label = _node_label(n)
        if not label and n.get("password") != "true":
            continue
        cls = n.get("cls", "")
        is_edit = "EditText" in cls

        if _OTP_INPUT_READY_RE.search(label):
            otp_indices.append(idx)

        is_birth_node = bool(
            _BIRTHDATE_SIGNUP_RE.search(label)
            or (is_edit and re.search(r"birth(?:day|date)|ngày\s*sinh", f"{label} {n.get('id', '')}", re.I))
        )
        if is_birth_node:
            birthdate_indices.append(idx)

        if _FORM_LAYER_MARKER_RE.search(label) or (
            is_edit
            and not is_birth_node
            and (n.get("password") == "true" or _EMAIL_EDIT_HINT_RE.search(label))
        ):
            form_indices.append(idx)

        if _POPUP_LOGIN_OVERLAY_RE.search(label) and not is_edit:
            popup_indices.append(idx)
            if re.search(r"log\s*in\s+to\s+tiktok|đăng\s*nhập\s+vào\s+tiktok", label, re.I):
                popup_title_indices.append(idx)

    # Layer cao nhất 0: Màn hình nhập mã OTP ("Verify email" / "Resend code") đè lên form hoặc popup cũ
    if otp_indices:
        first_otp_idx = otp_indices[0]
        lower_before_otp = [
            i for i in (form_indices + popup_indices + birthdate_indices) if i < first_otp_idx
        ]
        if lower_before_otp:
            cutoff = max(lower_before_otp) + 1
            if cutoff < len(nodes):
                return nodes[cutoff:]

    # Layer cao nhất 1: Form nhập Email/Phone/Password đè lên popup hoặc màn hình ngày sinh
    if form_indices:
        first_form_idx = form_indices[0]
        lower_candidates = [i for i in (popup_indices + birthdate_indices) if i < first_form_idx]
        if lower_candidates:
            cutoff = max(lower_candidates) + 1
            if cutoff < len(nodes):
                return nodes[cutoff:]

    # Layer cao nhất 2: Popup "Log in to TikTok Studio" đè lên màn hình "When's your birthdate?"
    if popup_indices:
        first_popup_idx = popup_indices[0]
        lower_birth = [i for i in birthdate_indices if i < first_popup_idx]
        if lower_birth:
            title_after_birth = [i for i in popup_title_indices if i > max(lower_birth)]
            cutoff = title_after_birth[0] if title_after_birth else (max(lower_birth) + 1)
            if cutoff < len(nodes):
                return nodes[cutoff:]

    return nodes


def is_otp_input_screen(nodes: list[dict[str, str]], screen_txt: str = "") -> bool:
    """Kiểm tra màn hình đã ở bước nhập mã OTP 6 chữ số ('Verify email' / 'Resend code') hay chưa."""
    top_nodes = extract_topmost_login_layer(nodes)
    txt = all_nodes_text(top_nodes) if top_nodes is not nodes else (screen_txt or all_nodes_text(top_nodes))
    return bool(_OTP_INPUT_READY_RE.search(txt))


def is_birthdate_or_signup_screen(nodes: list[dict[str, str]], screen_txt: str = "") -> bool:
    """Nhận diện màn hình đăng ký / hỏi ngày sinh ('When’s your birthdate?') và không nhầm khi popup Login đang đè lên trên."""
    top_nodes = extract_topmost_login_layer(nodes)
    txt = all_nodes_text(top_nodes) if top_nodes is not nodes else (screen_txt or all_nodes_text(top_nodes))
    if _POPUP_LOGIN_OVERLAY_RE.search(txt):
        return False
    if re.search(r"already\s+have\s+an\s+account|đã\s+có\s+tài\s+khoản", txt, re.I):
        return True
    if not _BIRTHDATE_SIGNUP_RE.search(txt):
        return False
    has_pwd = any(
        "EditText" in n.get("cls", "")
        and (
            n.get("password") == "true"
            or re.search(r"password|mật\s*khẩu", f"{n.get('text','')} {n.get('desc','')}", re.I)
        )
        for n in top_nodes
    )
    return not has_pwd


def find_red_login_link_on_signup(nodes: list[dict[str, str]]) -> tuple[dict[str, str] | None, float]:
    """Tìm nút/liên kết 'Log in' màu đỏ trên màn hình đăng ký ('Already have an account? Log in')."""
    exact = find_node(nodes, re.compile(r"^(?:log\s*in|đăng\s*nhập)$", re.I), prefer_topmost=True)
    if exact is not None and "EditText" not in exact.get("cls", ""):
        return exact, 0.5

    combined = find_node(
        nodes,
        re.compile(r"(?:already\s+have\s+an\s+account|đã\s+có\s+tài\s+khoản).*?(?:log\s*in|đăng\s*nhập)", re.I),
        prefer_topmost=True,
    )
    if combined is not None and "EditText" not in combined.get("cls", ""):
        return combined, 0.86

    for n in reversed(nodes):
        if "EditText" in n.get("cls", ""):
            continue
        label = (n.get("text") or n.get("desc") or "").strip()
        if not label or re.fullmatch(r"continue|next|tiếp\s*tục", label, re.I):
            continue
        if re.search(r"log\s*in\s+to\s+tiktok|đăng\s*nhập\s+vào\s+tiktok", label, re.I):
            continue
        if re.search(r"(?:log\s*in|đăng\s*nhập)", label, re.I):
            return n, 0.82
    return None, 0.5


def find_email_username_option(nodes: list[dict[str, str]]) -> dict[str, str] | None:
    """Tìm mục chọn đăng nhập bằng Email / Username trên layer trên cùng của TikTok Studio / TikTok."""
    method_patterns = (
        re.compile(
            r"use\s+phone\s*/\s*email\s*/\s*username|use\s+phone\s+or\s+email|"
            r"phone\s*/\s*email\s*/\s*username|"
            r"sử\s+dụng\s+số\s+điện\s+thoại.*email|đăng\s+nhập\s+bằng\s+email",
            re.IGNORECASE,
        ),
        re.compile(
            r"^(?:email\s*/\s*username|email\s*/\s*tên\s*người\s*dùng|email\s*hoặc\s*tên\s*người\s*dùng)$",
            re.IGNORECASE,
        ),
    )
    for pat in method_patterns:
        node = find_node(nodes, pat, prefer_topmost=True)
        if node is not None and "EditText" not in node.get("cls", ""):
            return node
    return None


def is_phone_only_login_tab(nodes: list[dict[str, str]], screen_txt: str = "") -> bool:
    """Kiểm tra xem có đang đứng ở tab nhập Số điện thoại khi tab Email / Username đang hiển thị bên cạnh không."""
    txt = screen_txt or all_nodes_text(nodes)
    has_email_tab = (
        find_node(nodes, re.compile(r"^(?:email\s*/\s*username|email\s*hoặc\s*tên\s*người\s*dùng|email)$", re.I))
        is not None
    )
    if not has_email_tab or not _PHONE_TAB_HINT_RE.search(txt):
        return False
    has_email_edit = any(
        "EditText" in n.get("cls", "")
        and re.search(r"email|username|tên\s*người\s*dùng|@", f"{n.get('text','')} {n.get('desc','')}", re.I)
        for n in nodes
    )
    return not has_email_edit


def _is_logged_in_screen(nodes: list[dict[str, str]]) -> bool:
    if find_node(nodes, re.compile(r"^(?:log\s*in|đăng\s*nhập|sign\s*up|đăng\s*ký)$", re.I)):
        return False
    hits = 0
    for n in nodes:
        for val in (n.get("text", ""), n.get("desc", "")):
            if val and _LOGGED_IN_NAV_RE.fullmatch(val.strip()):
                hits += 1
                break
    return hits >= 2


def _find_email_verify_or_send_code_node(nodes: list[dict[str, str]]) -> dict[str, str] | None:
    patterns = (
        re.compile(
            r"^(?:send\s*email|gửi\s*email|verify\s+via\s+email|verify\s+with\s+email|"
            r"send\s+code\s+to\s+email|xác\s+minh\s+qua\s+email|gửi\s+mã\s+qua\s+email|nhận\s+mã\s+qua\s+email)$",
            re.I,
        ),
        re.compile(r"\*{2,}.*@|[^@\s]+@[^@\s]+\.[^@\s]+", re.I),
        re.compile(r"^(?:send\s*code|gửi\s*mã)$", re.I),
    )
    for pat in patterns:
        node = find_node(nodes, pat)
        if node is not None and "EditText" not in node.get("cls", ""):
            return node
    return None


def _dismiss_common_popups(session, nodes: list[dict[str, str]], *, allow_welcome: bool = True) -> str:
    """Đóng hộp thoại xin quyền Android hoặc màn hình chào; KHÔNG BAO GIỜ bấm nhầm nút '✕ Close' của popup đăng nhập."""
    for n in nodes:
        if n.get("id") == "com.mumu.store:id/button1":
            session.tap_node(n)
            return n.get("text") or n.get("desc") or "MuMu button1"
    perm = find_node(nodes, _SYSTEM_PERMISSION_RE, prefer_topmost=True)
    if perm is not None and "EditText" not in perm.get("cls", ""):
        session.tap_node(perm)
        return perm.get("text") or perm.get("desc") or "Permission"
    if allow_welcome:
        pop = find_node(nodes, _WELCOME_POPUP_RE, prefer_topmost=True)
        if pop is not None and "EditText" not in pop.get("cls", ""):
            session.tap_node(pop)
            return pop.get("text") or pop.get("desc") or "Welcome"
    return ""


def run(ctx: ActionContext) -> ActionContext:
    """Mở TikTok Studio / TikTok trên MuMuPlayer và đăng nhập bằng Email + Mật khẩu."""
    ctx.check_cancelled()
    session = ctx.mumu_session
    if session is None:
        raise AutopostStepError("Chưa khởi tạo máy ảo MuMuPlayer ở bước 01.")

    ctx.emit_stage(ACTION_NAME, f"Mở TikTok Studio trên MuMu #{session.vm_index} để đăng nhập {ctx.account.email}")
    pkg = session.launch_studio_or_tiktok()
    ctx.human_pause(f"Đang mở ứng dụng {pkg} trên MuMuPlayer")

    email_entered = False
    password_entered = False
    login_submitted = False
    send_code_clicked = False
    captcha_notified = False

    deadline = time.monotonic() + max(180.0, ctx.captcha_wait_timeout + 90.0)
    while time.monotonic() < deadline:
        ctx.check_cancelled()
        nodes = session.dump_nodes()
        active_nodes = extract_topmost_login_layer(nodes)
        screen_txt = all_nodes_text(active_nodes)

        # 0. Kiểm tra lỗi đăng nhập rõ ràng
        err_m = _FATAL_LOGIN_ERR_RE.search(screen_txt)
        if err_m and (email_entered or login_submitted):
            capture_step_screenshot(ctx, "02_login_error")
            raise AutopostStepError(f"TikTok báo lỗi khi đăng nhập: {err_m.group(0)}")

        # 1. Đã vào thẳng tài khoản
        if _is_logged_in_screen(active_nodes) and not _OTP_SCREEN_RE.search(screen_txt):
            ctx.logged_in = True
            ctx.needs_email_otp = False
            ctx.last_login_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ctx.emit_fields({"last_login_at": ctx.last_login_at})
            capture_step_screenshot(ctx, "02_login_success")
            ctx.progress(f"Đăng nhập thành công tài khoản {ctx.account.email} trên MuMuPlayer!")
            return ctx

        # 2. Nếu hiện CAPTCHA -> chờ người dùng giải trực tiếp trên MuMuPlayer
        if _CAPTCHA_RE.search(screen_txt):
            if not captcha_notified:
                capture_step_screenshot(ctx, "02_captcha_prompt")
                ctx.progress(
                    "⚠️ TikTok hiển thị CAPTCHA trên MuMuPlayer — vui lòng tự kéo/giải trực tiếp trên cửa sổ MuMuPlayer..."
                )
                captcha_notified = True
            time.sleep(2.0)
            continue

        # 3. Nếu đã nhập Email hoặc bấm đăng nhập và xuất hiện màn hình Verify email / OTP
        if (email_entered or login_submitted) and (
            is_otp_input_screen(active_nodes, screen_txt)
            or _OTP_SCREEN_RE.search(screen_txt)
            or (login_submitted and _find_email_verify_or_send_code_node(active_nodes))
        ):
            # Nếu đã ở sẵn màn hình nhập 6 chữ số ("Verify email" / "Use the link or enter the code sent to ...")
            # thì mã đã được gửi sẵn — KHÔNG nhấn lại hay chạm nhầm dòng email/Resend code!
            if not is_otp_input_screen(active_nodes, screen_txt) and not send_code_clicked:
                btn_node = _find_email_verify_or_send_code_node(active_nodes)
                if btn_node is not None:
                    label = btn_node.get("text") or btn_node.get("desc") or "Email"
                    session.tap_node(btn_node)
                    send_code_clicked = True
                    ctx.progress(f"Đã nhấn nút gửi mã Email ('{label}') trên MuMuPlayer.")
                    capture_step_screenshot(ctx, "02_email_verify_clicked")
                    ctx.human_pause("Chờ sau khi nhấn gửi Email nhận mã")
                    # Nếu xuất hiện nút Send code / Gửi mã ở bước kế tiếp thì bấm tiếp
                    nodes2 = extract_topmost_login_layer(session.dump_nodes())
                    send2 = find_node(nodes2, re.compile(r"^(?:send\s*code|gửi\s*mã)$", re.I), prefer_topmost=True)
                    if send2 is not None and "EditText" not in send2.get("cls", ""):
                        session.tap_node(send2)
                        ctx.human_pause("Đã nhấn nút Gửi mã xác minh về Email")

            ctx.needs_email_otp = True
            ctx.otp_sent_at = datetime.now()
            ctx.otp_app_pid = session.app_pid(pkg)
            capture_step_screenshot(ctx, "02_otp_required")
            ctx.progress(
                "Đã tới màn hình Verify email (nhập mã OTP) -> chuyển sang bước 03 mở Chrome ẩn trên máy tính lấy mã!"
            )
            return ctx

        # 4. Đóng các hộp thoại xin quyền / chào mừng ban đầu (TUYỆT ĐỐI không bấm nhầm nút '✕ Close' trên popup đăng nhập)
        on_login_overlay_or_form = bool(
            _POPUP_LOGIN_OVERLAY_RE.search(screen_txt)
            or find_email_username_option(active_nodes)
            or any(
                "EditText" in n.get("cls", "")
                and not re.search(
                    r"birth(?:day|date)|ngày\s*sinh",
                    f"{n.get('text','')} {n.get('desc','')} {n.get('id','')}",
                    re.I,
                )
                for n in active_nodes
            )
        )
        dismissed_label = _dismiss_common_popups(
            session,
            active_nodes,
            allow_welcome=not on_login_overlay_or_form,
        )
        if dismissed_label:
            ctx.human_pause(f"Đã đóng hộp thoại ('{dismissed_label}')")
            continue

        # 5. ƯU TIÊN LAYER TRÊN CÙNG TRƯỚC:
        # 5.1. Khi popup "Log in to TikTok Studio" hoặc tab chọn phương thức đang nổi trên cùng,
        # chọn "Use phone / email / username" hoặc tab "Email / Username" trước (không bị click nhầm xuống layer chìm)
        if not email_entered and not login_submitted:
            use_method = find_email_username_option(active_nodes)
            if use_method is not None and (
                is_phone_only_login_tab(active_nodes, screen_txt)
                or not any(
                    "EditText" in n.get("cls", "")
                    and not re.search(r"birth(?:day|date)|ngày\s*sinh", f"{n.get('text','')} {n.get('desc','')} {n.get('id','')}", re.I)
                    and re.search(r"email|username|tên\s*người\s*dùng|password|mật\s*khẩu", f"{n.get('text','')} {n.get('desc','')}", re.I)
                    for n in active_nodes
                )
            ):
                label = use_method.get("text") or use_method.get("desc") or "Email / Username"
                session.tap_node(use_method)
                ctx.human_pause(f"Đã chọn '{label}' ở layer trên cùng")
                continue

        # 5.2. Nếu layer trên cùng là form nhập Email & Mật khẩu
        edits = [
            e
            for e in find_all_nodes(active_nodes, re.compile(r".*"), cls_contains="EditText")
            if not re.search(r"birth(?:day|date)|ngày\s*sinh", f"{e.get('text','')} {e.get('desc','')} {e.get('id','')}", re.I)
        ]
        pwd_edit = next(
            (
                e
                for e in reversed(edits)
                if e.get("password") == "true"
                or re.search(r"password|mật\s*khẩu", f"{e.get('text','')} {e.get('desc','')}", re.I)
            ),
            None,
        )
        email_edit = next(
            (
                e
                for e in reversed(edits)
                if e is not pwd_edit
                and re.search(r"email|username|tên\s*người\s*dùng|@|\.", f"{e.get('text','')} {e.get('desc','')}", re.I)
            ),
            None,
        )
        if (
            email_edit is None
            and len(edits) >= 1
            and edits[-1] is not pwd_edit
            and not email_entered
            and not is_birthdate_or_signup_screen(active_nodes, screen_txt)
            and not is_phone_only_login_tab(active_nodes, screen_txt)
            and _EMAIL_LOGIN_CUE_RE.search(screen_txt)
            and not re.search(r"birth(?:day|date)|ngày\s*sinh", screen_txt, re.I)
        ):
            email_edit = edits[-1]

        # Chuyển từ tab Phone sang tab Email / Username nếu có
        if not email_entered and email_edit is None:
            email_tab = find_node(
                active_nodes,
                re.compile(r"^(?:email\s*/\s*username|email\s*hoặc\s*tên\s*người\s*dùng|email)$", re.I),
                prefer_topmost=True,
            )
            if email_tab is not None and "EditText" not in email_tab.get("cls", ""):
                session.tap_node(email_tab)
                ctx.human_pause("Đã chọn tab Email / Username")
                continue

        # Chuyển từ đăng nhập bằng mã sang đăng nhập bằng mật khẩu nếu TikTok hỏi
        if email_entered and not password_entered and pwd_edit is None:
            pwd_switch = find_node(
                active_nodes,
                re.compile(r"log\s*in\s+with\s+password|đăng\s+nhập\s+bằng\s+mật\s+khẩu|use\s+password", re.I),
                prefer_topmost=True,
            )
            if pwd_switch is not None:
                session.tap_node(pwd_switch)
                ctx.human_pause("Chuyển sang chế độ nhập mật khẩu")
                continue

        if email_edit is not None and not email_entered:
            ctx.progress(f"Đang nhập Email đăng nhập trên MuMuPlayer: {ctx.account.email}")
            session.input_text(ctx.account.email, node=email_edit, clear=True)
            email_entered = True
            ctx.human_pause("Đã nhập xong Email")
            # Nếu không có ô mật khẩu cùng màn hình, bấm Continue / Next
            if pwd_edit is None:
                nodes_after_email = extract_topmost_login_layer(session.dump_nodes())
                cont_btn = find_node(
                    nodes_after_email,
                    re.compile(r"^(?:continue|next|tiếp\s*tục|tiếp)$", re.I),
                    prefer_topmost=True,
                )
                if cont_btn is not None and "EditText" not in cont_btn.get("cls", ""):
                    session.tap_node(cont_btn)
                    ctx.human_pause("Đã bấm Tiếp tục sau khi nhập Email")
            continue

        if pwd_edit is not None and not password_entered:
            ctx.progress("Đang nhập Mật khẩu TikTok trên MuMuPlayer...")
            session.input_text(ctx.account.password, node=pwd_edit, clear=True)
            password_entered = True
            ctx.human_pause("Đã nhập xong Mật khẩu")
            continue

        if (email_entered and password_entered) and not login_submitted:
            submit_btn = find_node(
                active_nodes,
                re.compile(r"^(?:log\s*in|đăng\s*nhập|continue|tiếp\s*tục)$", re.I),
                prefer_topmost=True,
            )
            if submit_btn is not None and "EditText" not in submit_btn.get("cls", ""):
                session.tap_node(submit_btn)
                login_submitted = True
                ctx.human_pause("Đã bấm nút Đăng nhập, chờ TikTok phản hồi")
                continue

        # 6. CHỈ khi không có popup Login hay form nhập đè lên trên mới xử lý màn hình ngày sinh / đăng ký
        if not login_submitted and is_birthdate_or_signup_screen(active_nodes, screen_txt):
            login_link, bias_x = find_red_login_link_on_signup(active_nodes)
            if login_link is not None:
                session.tap_node(login_link, bias_x=bias_x)
                ctx.progress("Đang ở màn hình đăng ký/ngày sinh -> nhấn vào nút 'Log in' màu đỏ để mở popup đăng nhập.")
                capture_step_screenshot(ctx, "02_clicked_red_login")
                ctx.human_pause("Chờ mở cửa sổ chọn phương thức đăng nhập")
                continue
            time.sleep(1.5)
            continue

        # 7. Điều hướng từ màn hình chào mừng bình thường (nếu có)
        login_btn = find_node(
            active_nodes,
            re.compile(r"^(?:log\s*in|đăng\s*nhập|log\s*in\s+to\s+tiktok)$", re.I),
            prefer_topmost=True,
        )
        if login_btn is not None and not login_submitted and "EditText" not in login_btn.get("cls", ""):
            session.tap_node(login_btn)
            ctx.human_pause("Đã bấm nút Log in trên màn hình chào")
            continue

        time.sleep(1.5)

    capture_step_screenshot(ctx, "02_login_timeout")
    raise AutopostStepError("Quá thời gian chờ đăng nhập TikTok Studio / TikTok trên MuMuPlayer.")
