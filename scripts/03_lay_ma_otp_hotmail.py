"""Hành động 03: Khi TikTok yêu cầu mã truy cập, mở tab https://socialautopro.com/tools/hotmail-oauth,
chọn Server V2, nhập full dòng reg.txt, bấm Đọc Email, chờ 30s, kiểm tra email ±10 phút & lấy mã 6 số."""

from __future__ import annotations

from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import re
import time

from autopost.accounts_reader import strip_leading_row_number
from scripts.context import (
    DEFAULT_DELAY_RANGE,
    ActionContext,
    AutopostStepError,
    capture_step_screenshot,
    wait_human_delay,
)

ACTION_NAME = "03_lay_ma_otp_hotmail"

SOCIALAUTOPRO_MAIL_URL = "https://socialautopro.com/tools/hotmail-oauth"
SIX_DIGITS_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
LABELLED_CODE_RE = re.compile(
    r"(?:verification\s+code|security\s+code|login\s+code|your\s+code|code|mã\s+xác\s+(?:minh|thực)|mã\s+đăng\s+nhập)"
    r"\s*(?:is\b|là\b)?\s*[:：\-]?\s*(\d{6})(?!\d)",
    re.IGNORECASE,
)

_EN_MONTH_RE = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)


def extract_six_digit_code(text: str) -> str | None:
    """Trích xuất mã xác minh 6 chữ số từ nội dung thư TikTok."""
    if not text:
        return None
    labelled = LABELLED_CODE_RE.findall(text)
    if labelled:
        return labelled[0]
    # Loại bỏ các cụm 6 số của mã màu hex (#FFFFFF)
    cleaned = re.sub(r"#[0-9a-fA-F]{6}\b", " ", text)
    matches = SIX_DIGITS_RE.findall(cleaned)
    for candidate in matches:
        return candidate
    return None


def _to_local_naive(dt: datetime, ref_now: datetime) -> datetime:
    """Chuẩn hóa datetime (có thể có tzinfo) về cùng hệ quy chiếu với ref_now."""
    if dt.tzinfo is not None:
        if ref_now.tzinfo is not None:
            return dt.astimezone(ref_now.tzinfo)
        return dt.astimezone().replace(tzinfo=None)
    if ref_now.tzinfo is not None:
        return dt.replace(tzinfo=ref_now.tzinfo)
    return dt


def _parse_12_24_time(hour: int, minute: int, second: int, ampm: str | None) -> tuple[int, int, int] | None:
    if not (0 <= minute <= 59 and 0 <= second <= 59):
        return None
    if ampm:
        ap = ampm.upper()
        if not (1 <= hour <= 12):
            return None
        if ap == "AM":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif not (0 <= hour <= 23):
        return None
    return hour, minute, second


def _resolve_dmy_mdy(a: int, b: int, year: int, h: int, m: int, s: int, ref_now: datetime) -> datetime | None:
    candidates: list[datetime] = []
    if 1 <= b <= 12 and 1 <= a <= 31:
        try:
            candidates.append(datetime(year, b, a, h, m, s))
        except ValueError:
            pass
    if 1 <= a <= 12 and 1 <= b <= 31 and a != b:
        try:
            candidates.append(datetime(year, a, b, h, m, s))
        except ValueError:
            pass
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    # Nếu cả ngày và tháng đều <= 12, ưu tiên ngày trùng với ref_now.date() hoặc mặc định DD/MM/YYYY
    for cand in candidates:
        if cand.date() == ref_now.date():
            return cand
    return candidates[0]


def parse_email_timestamp(text: str, *, now: datetime | None = None) -> datetime | None:
    """Phân tích mốc thời gian nhận email từ văn bản thẻ/nội dung thư trên socialautopro."""
    if not text:
        return None
    ref_now = now or datetime.now()
    clean_txt = re.sub(r"\s+", " ", str(text).replace("\u00a0", " ")).strip()
    if not clean_txt:
        return None

    # 1. Thời gian tương đối (tiếng Việt & tiếng Anh)
    if re.search(r"\b(?:vừa\s*xong|just\s*now|vài\s*giây\s*trước|a\s+few\s+seconds\s+ago)\b", clean_txt, re.I):
        return ref_now

    rel_patterns = (
        (r"(\d+)\s*(?:giây|seconds?|secs?|s)\s*(?:trước|ago)\b", "seconds"),
        (r"(\d+)\s*(?:phút|minutes?|mins?|m)\s*(?:trước|ago)\b", "minutes"),
        (r"(\d+)\s*(?:giờ|tiếng|hours?|hrs?|h)\s*(?:trước|ago)\b", "hours"),
        (r"(\d+)\s*(?:ngày|days?|d)\s*(?:trước|ago)\b", "days"),
    )
    for pat, unit in rel_patterns:
        m = re.search(pat, clean_txt, re.I)
        if m:
            val = int(m.group(1))
            return ref_now - timedelta(**{unit: val})

    if re.search(r"\b(?:hôm\s*qua|yesterday)\b", clean_txt, re.I):
        return ref_now - timedelta(days=1)

    # 2. ISO 8601: YYYY-MM-DD[T ]HH:MM(:SS)?(.fff)?(Z|[+-]HH:?MM)?
    iso_m = re.search(
        r"\b(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\b",
        clean_txt,
    )
    if iso_m:
        iso_str = iso_m.group(1)
        if iso_str.endswith("Z"):
            iso_str = iso_str[:-1] + "+00:00"
        elif re.search(r"[+-]\d{4}$", iso_str):
            iso_str = iso_str[:-2] + ":" + iso_str[-2:]
        try:
            return _to_local_naive(datetime.fromisoformat(iso_str), ref_now)
        except ValueError:
            pass

    # 3. RFC 2822 (vd: Thu, 26 Nov 2026 07:18:05 +0000)
    rfc_m = re.search(
        rf"\b(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,\s*)?\d{{1,2}}\s+{_EN_MONTH_RE}\s+\d{{4}}\s+\d{{1,2}}:\d{{2}}(?::\d{{2}})?\s*(?:GMT|UTC|[+-]\d{{4}})\b",
        clean_txt,
        re.I,
    )
    if rfc_m:
        try:
            dt = parsedate_to_datetime(rfc_m.group(0))
            return _to_local_naive(dt, ref_now)
        except Exception:
            pass

    # 4a. Ngày trước giờ: DD/MM/YYYY HH:MM(:SS)? (AM|PM)?
    dmy_time_m = re.search(
        r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})[\s,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?\b",
        clean_txt,
        re.I,
    )
    if dmy_time_m:
        a, b, y_raw = int(dmy_time_m.group(1)), int(dmy_time_m.group(2)), int(dmy_time_m.group(3))
        year = y_raw + 2000 if y_raw < 100 else y_raw
        hms = _parse_12_24_time(
            int(dmy_time_m.group(4)),
            int(dmy_time_m.group(5)),
            int(dmy_time_m.group(6) or 0),
            dmy_time_m.group(7),
        )
        if hms is not None:
            resolved = _resolve_dmy_mdy(a, b, year, *hms, ref_now)
            if resolved is not None:
                return _to_local_naive(resolved, ref_now)

    # 4b. Giờ trước ngày: HH:MM(:SS)? (AM|PM)? DD/MM/YYYY
    time_dmy_m = re.search(
        r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?[\s,]+(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b",
        clean_txt,
        re.I,
    )
    if time_dmy_m:
        hms = _parse_12_24_time(
            int(time_dmy_m.group(1)),
            int(time_dmy_m.group(2)),
            int(time_dmy_m.group(3) or 0),
            time_dmy_m.group(4),
        )
        a, b, y_raw = int(time_dmy_m.group(5)), int(time_dmy_m.group(6)), int(time_dmy_m.group(7))
        year = y_raw + 2000 if y_raw < 100 else y_raw
        if hms is not None:
            resolved = _resolve_dmy_mdy(a, b, year, *hms, ref_now)
            if resolved is not None:
                return _to_local_naive(resolved, ref_now)

    # 5. Tên tháng tiếng Anh (Nov 26, 2026 2:18 PM hoặc 26 Nov 2026 14:18:05)
    en_patterns = (
        rf"\b({_EN_MONTH_RE})\s+(\d{{1,2}}),?\s+(\d{{4}})[\s,]+(\d{{1,2}}):(\d{{2}})(?::(\d{{2}}))?\s*(AM|PM)?\b",
        rf"\b(\d{{1,2}})\s+({_EN_MONTH_RE})\s+(\d{{4}})[\s,]+(\d{{1,2}}):(\d{{2}})(?::(\d{{2}}))?\s*(AM|PM)?\b",
    )
    for idx, pat in enumerate(en_patterns):
        m = re.search(pat, clean_txt, re.I)
        if m:
            if idx == 0:
                mon_str, day_str, year_str = m.group(1), m.group(2), m.group(3)
            else:
                day_str, mon_str, year_str = m.group(1), m.group(2), m.group(3)
            hms = _parse_12_24_time(
                int(m.group(4)), int(m.group(5)), int(m.group(6) or 0), m.group(7)
            )
            if hms is not None:
                for fmt in ("%b %d %Y", "%B %d %Y"):
                    try:
                        base_dt = datetime.strptime(f"{mon_str} {day_str} {year_str}", fmt)
                        return _to_local_naive(base_dt.replace(hour=hms[0], minute=hms[1], second=hms[2]), ref_now)
                    except ValueError:
                        continue

    # 6. Chỉ có giờ HH:MM(:SS)? (AM|PM)? -> ghép ngày gần nhất quanh ref_now (xử lý qua nửa đêm)
    t_only = re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?\b", clean_txt, re.I)
    if t_only:
        hms = _parse_12_24_time(
            int(t_only.group(1)),
            int(t_only.group(2)),
            int(t_only.group(3) or 0),
            t_only.group(4),
        )
        if hms is not None:
            base = ref_now.replace(hour=hms[0], minute=hms[1], second=hms[2], microsecond=0)
            candidates = [base + timedelta(days=offset) for offset in (-1, 0, 1)]
            return min(candidates, key=lambda c: abs((ref_now - c).total_seconds()))

    return None


def is_email_within_minutes(
    text: str,
    *,
    max_diff_minutes: float = 10.0,
    now: datetime | None = None,
) -> tuple[bool | None, str]:
    """Kiểm tra email có nằm trong khoảng ±max_diff_minutes so với hiện tại hay không."""
    ref_now = now or datetime.now()
    parsed_dt = parse_email_timestamp(text, now=ref_now)
    if parsed_dt is None:
        return None, "không tìm thấy mốc thời gian trên email"
    diff_sec = abs((ref_now - parsed_dt).total_seconds())
    is_fresh = diff_sec <= float(max_diff_minutes) * 60.0
    return is_fresh, f"email lúc {parsed_dt:%Y-%m-%d %H:%M:%S}, lệch {diff_sec / 60:.1f} phút"


def _sleep_with_cancel(seconds: float, sleep_fn, stop_event) -> None:
    if seconds <= 0:
        return
    if sleep_fn is time.sleep and stop_event is not None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if stop_event.is_set():
                raise AutopostStepError("Đã nhận yêu cầu dừng từ người dùng.")
            time.sleep(min(0.5, max(0.05, deadline - time.monotonic())))
    else:
        if stop_event is not None and stop_event.is_set():
            raise AutopostStepError("Đã nhận yêu cầu dừng từ người dùng.")
        sleep_fn(seconds)


def fetch_otp_from_socialautopro_v2(
    oauth_line: str,
    *,
    browser_context=None,
    tiktok_page=None,
    action_delay_range: tuple[float, float] = DEFAULT_DELAY_RANGE,
    wait_after_read_seconds: float = 30.0,
    max_email_age_minutes: float = 10.0,
    max_wait_seconds: float = 180.0,
    previous_code: str = "",
    on_progress=None,
    stop_event=None,
    sleep_fn=time.sleep,
    now_fn=datetime.now,
) -> str:
    """Mở tab socialautopro.com/tools/hotmail-oauth trên ShardX, chọn Server V2, dán full dòng reg.txt,
    chờ 30s đọc email ±10 phút, copy mã 6 số, chờ ngẫu nhiên và đóng tab quay lại TikTok."""
    clean_oauth = strip_leading_row_number(oauth_line)
    if not clean_oauth or "|" not in clean_oauth:
        raise AutopostStepError(
            "Tài khoản yêu cầu mã xác minh Email nhưng dòng đầu vào chưa có chuỗi Hotmail OAuth (email|pass|token|client_id)."
        )

    low_d, high_d = action_delay_range

    def report(msg: str) -> None:
        if on_progress is not None:
            on_progress(msg)

    def pause(reason: str) -> None:
        if stop_event is not None and stop_event.is_set():
            raise AutopostStepError("Đã nhận yêu cầu dừng từ người dùng.")
        wait_human_delay(low_d, high_d, reason=reason, on_progress=on_progress, sleep_fn=sleep_fn)

    def _run_on_mail_page(mail_page) -> str:
        report(f"Đang mở tab mới tới {SOCIALAUTOPRO_MAIL_URL}...")
        mail_page.goto(SOCIALAUTOPRO_MAIL_URL, wait_until="domcontentloaded", timeout=45000)
        pause("Đã tải trang socialautopro hotmail-oauth")

        # 1. Nhấn vào Server V2
        server_v2 = mail_page.get_by_role("button", name=re.compile(r"^\s*Server\s*V2\s*$", re.I)).first
        if server_v2.count() == 0:
            server_v2 = mail_page.locator('button:has-text("Server V2")').first
        server_v2.wait_for(state="visible", timeout=30000)
        report("Đang nhấn vào 'Server V2'...")
        server_v2.scroll_into_view_if_needed(timeout=10000)
        server_v2.click(timeout=30000)
        pause("Đã nhấn chọn Server V2")

        settle_deadline = time.monotonic() + 30.0
        while time.monotonic() < settle_deadline:
            if server_v2.is_enabled():
                break
            _sleep_with_cancel(0.5, sleep_fn, stop_event)
        else:
            raise AutopostStepError("Nút 'Server V2' trên socialautopro.com không phản hồi.")

        # 2. Nhấn vào ô ở giữa màn hình và nhập vào 'full dòng' từ reg.txt
        textbox = mail_page.locator("textarea").first
        try:
            if textbox.count() == 0 or not textbox.is_visible():
                textbox = mail_page.get_by_role("textbox").first
        except Exception:
            textbox = mail_page.get_by_role("textbox").first
        textbox.wait_for(state="visible", timeout=20000)
        textbox.scroll_into_view_if_needed(timeout=10000)
        textbox.click(timeout=15000)
        textbox.fill(clean_oauth, timeout=20000)
        pause("Đã nhập full dòng reg.txt vào ô giữa màn hình")

        # 3. Nhấn nút Đọc Email bên dưới và chờ 30s kiểm tra email ±10 phút
        read_btn = mail_page.get_by_role("button", name=re.compile(r"Đọc\s*(?:Email|mail)", re.IGNORECASE)).first
        read_btn.wait_for(state="visible", timeout=20000)

        deadline = time.monotonic() + max_wait_seconds
        attempt = 0
        last_err = ""

        while time.monotonic() < deadline:
            attempt += 1
            wait_s = wait_after_read_seconds if attempt == 1 else min(20.0, wait_after_read_seconds)
            report(f"Đang nhấn 'Đọc Email' bên dưới (lần {attempt}) và chờ {int(wait_s)}s...")
            read_btn.scroll_into_view_if_needed(timeout=10000)
            read_btn.click(timeout=20000)
            _sleep_with_cancel(wait_s, sleep_fn, stop_event)

            try:
                result_box = mail_page.locator("div.rounded-xl.border.bg-green-50").first
                if result_box.count() > 0 and result_box.is_visible():
                    items = result_box.locator("div.bg-white.rounded-lg")
                    if items.count() == 0 or not items.first.is_visible():
                        header_toggle = result_box.locator("div.cursor-pointer").first
                        if header_toggle.count() > 0:
                            header_toggle.click(timeout=10000)
                            _sleep_with_cancel(1.5, sleep_fn, stop_event)

                    tiktok_cards = items.filter(has_text=re.compile(r"tiktok", re.IGNORECASE))
                    candidate_card = tiktok_cards.first if tiktok_cards.count() > 0 else (items.first if items.count() > 0 else None)

                    if candidate_card is not None:
                        preview_txt = candidate_card.inner_text(timeout=8000)
                        fresh, fresh_reason = is_email_within_minutes(
                            preview_txt,
                            max_diff_minutes=max_email_age_minutes,
                            now=now_fn(),
                        )
                        if fresh is False:
                            last_err = (
                                f"Email mới nhất nằm ngoài khoảng ±{int(max_email_age_minutes)} phút "
                                f"({fresh_reason}), bỏ qua chờ email mới..."
                            )
                        else:
                            chosen_code = extract_six_digit_code(preview_txt) if fresh is True else None
                            if not chosen_code:
                                candidate_card.click(timeout=12000)
                                _sleep_with_cancel(2.0, sleep_fn, stop_event)
                                modal = mail_page.locator("div.fixed.inset-0").filter(has=mail_page.locator("h4")).first
                                modal.wait_for(state="visible", timeout=12000)
                                full_content = modal.inner_text(timeout=10000)
                                iframe = modal.locator('iframe[title="Email content"]')
                                if iframe.count() > 0:
                                    try:
                                        full_content += "\n" + iframe.content_frame.locator("body").inner_text(timeout=10000)
                                    except Exception:
                                        pass

                                if fresh is None:
                                    fresh, fresh_reason = is_email_within_minutes(
                                        full_content,
                                        max_diff_minutes=max_email_age_minutes,
                                        now=now_fn(),
                                    )
                                if fresh is False:
                                    last_err = (
                                        f"Email mới nhất nằm ngoài khoảng ±{int(max_email_age_minutes)} phút "
                                        f"({fresh_reason}), bỏ qua..."
                                    )
                                    try:
                                        mail_page.keyboard.press("Escape")
                                    except Exception:
                                        pass
                                else:
                                    chosen_code = extract_six_digit_code(full_content)
                                    if not chosen_code:
                                        last_err = "Đã mở email mới nhất nhưng chưa thấy mã 6 chữ số."
                                        try:
                                            mail_page.keyboard.press("Escape")
                                        except Exception:
                                            pass

                            if chosen_code and chosen_code == previous_code:
                                last_err = "Hộp thư vẫn hiển thị mã OTP đã dùng. Đang chờ mã mới."
                                try:
                                    mail_page.keyboard.press("Escape")
                                except Exception:
                                    pass
                            elif chosen_code:
                                try:
                                    mail_page.evaluate(
                                        "(c) => navigator.clipboard && navigator.clipboard.writeText(c).catch(() => {})",
                                        chosen_code,
                                    )
                                except Exception:
                                    pass
                                report(f"Đã copy mã xác minh 6 chữ số: {chosen_code} ({fresh_reason})")
                                pause("Đã copy mã OTP 6 chữ số, chuẩn bị tắt tab socialautopro")
                                return chosen_code
                    else:
                        last_err = "Hộp thư Server V2 chưa có email nào."
                else:
                    last_err = "Chưa hiển thị khung kết quả đọc email trên Server V2."
            except AutopostStepError:
                raise
            except Exception as err:
                last_err = str(err)
                try:
                    mail_page.keyboard.press("Escape")
                except Exception:
                    pass

            if time.monotonic() < deadline:
                report(f"Lần {attempt}: {last_err} -> chờ vài giây rồi bấm 'Đọc Email' lại...")
                pause("Nghỉ trước khi đọc lại hộp thư")

        raise AutopostStepError(
            f"Không lấy được mã xác minh 6 số hợp lệ (±{int(max_email_age_minutes)} phút) "
            f"từ socialautopro Server V2 sau {int(max_wait_seconds)}s ({last_err})."
        )

    if browser_context is not None:
        mail_page = browser_context.new_page()
        try:
            mail_page.bring_to_front()
            return _run_on_mail_page(mail_page)
        finally:
            try:
                if not mail_page.is_closed():
                    mail_page.close()
            except Exception:
                pass
            if tiktok_page is not None:
                try:
                    if not tiktok_page.is_closed():
                        tiktok_page.bring_to_front()
                except Exception:
                    pass

    # Mở Chromium ẩn đi kèm Playwright (độc lập hoàn toàn với Google Chrome của máy, mạng trực tiếp không proxy)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        from patchright.sync_api import sync_playwright

    with sync_playwright() as pw:
        report("Đang mở trình duyệt Chromium ẩn của Playwright (độc lập, không dùng Chrome của máy & không gắn proxy) để đọc mã OTP...")
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context()
            mail_page = context.new_page()
            return _run_on_mail_page(mail_page)
        finally:
            try:
                browser.close()
            finally:
                report("Đã tắt trình duyệt Chromium ẩn sau khi lấy mã, quay lại MuMuPlayer để nhập mã.")


def run(ctx: ActionContext) -> ActionContext:
    """Lấy mã OTP 6 số từ socialautopro.com (Server V2) bằng trình duyệt ẩn trên máy tính (giữ nguyên MuMuPlayer)."""
    ctx.check_cancelled()
    if not ctx.needs_email_otp:
        ctx.progress("Tài khoản đã đăng nhập thẳng, bỏ qua bước đọc mã OTP trên socialautopro.")
        return ctx

    ctx.emit_stage(
        ACTION_NAME,
        "Đang mở trình duyệt ẩn (headless) vào socialautopro.com/tools/hotmail-oauth (Server V2) lấy mã OTP 6 số",
    )
    oauth_line = ctx.account.clean_oauth_line or ctx.account.hotmail_oauth_line

    code = fetch_otp_from_socialautopro_v2(
        oauth_line,
        browser_context=None,
        tiktok_page=None,
        action_delay_range=ctx.action_delay_range,
        wait_after_read_seconds=ctx.otp_wait_seconds,
        max_email_age_minutes=10.0,
        max_wait_seconds=ctx.otp_max_wait_seconds,
        previous_code=ctx.otp_code,
        on_progress=ctx.on_progress,
        stop_event=ctx.stop_event,
        sleep_fn=ctx.sleep_fn,
    )
    ctx.otp_code = code
    ctx.emit_fields({"otp_code": code})
    return ctx
