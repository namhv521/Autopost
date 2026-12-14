"""Ngữ cảnh dùng chung, khoảng chờ ngẫu nhiên, tạo tên/tiểu sử Việt Nam và tiện ích DOM."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import random
import re
import time
from typing import Any, Callable

from autopost.accounts_reader import TikTokAccountInput
from autopost.browser.mumu_engine import MuMuController, MuMuDeviceSession
from autopost.browser.proxy_relay import LocalProxyRelay, ProxyConfig
from autopost.browser.shardx_engine import ShardXBrowserSession

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
DEFAULT_DELAY_RANGE = (7.0, 10.0)

VN_LAST_NAMES = (
    "Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ",
    "Võ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương", "Lý", "Phùng",
)
VN_FIRST_NAMES = (
    "Anh", "Vy", "Linh", "Nhi", "Trang", "Hương", "Huyền", "Tâm",
    "Nam", "Khang", "Phúc", "Đạt", "Huy", "Quân", "Dũng", "Khoa",
    "My", "Châu", "Ngân", "Trâm", "Thư", "Yến", "Hà", "Lan", "Hải", "Hưng",
)

DEFAULT_VIETNAMESE_BIOS = (
    "Chia sẻ điều tích cực mỗi ngày ✨",
    "Góc nhỏ lưu giữ khoảnh khắc đẹp 🌿",
    "Cảm ơn bạn đã ghé thăm kênh nha 💕",
    "Review chân thật - Chia sẻ hữu ích 📌",
    "Năng lượng tích cực mỗi ngày ☀️",
    "Theo dõi mình để xem thêm video mới nhé 🎬",
    "Cuộc sống đơn giản, vui vẻ mỗi ngày 🌸",
    "Lưu lại những điều thú vị quanh ta ✨",
    "Mỗi ngày một niềm vui nho nhỏ 🍀",
    "Đam mê sáng tạo và khám phá điều mới 🚀",
)


class AutopostStepError(RuntimeError):
    """Lỗi có kiểm soát tại một bước trong luồng scripts/."""


class MuMuBlankScreenError(AutopostStepError):
    """Màn hình trắng hoặc đen kéo dài sau khi gửi OTP."""


def generate_vietnamese_name(rng: random.Random | None = None) -> str:
    """Sinh tên tiếng Việt hai âm tiết gồm một họ và một tên."""
    r = rng or random
    return f"{r.choice(VN_LAST_NAMES)} {r.choice(VN_FIRST_NAMES)}"


def pick_random_bio(bios_path: Path | None = None, rng: random.Random | None = None) -> str:
    """Chọn ngẫu nhiên 1 câu tiểu sử tiếng Việt (giới hạn <= 80 ký tự của TikTok)."""
    r = rng or random
    candidates: list[str] = []
    if bios_path is not None and Path(bios_path).is_file():
        try:
            raw = Path(bios_path).read_text(encoding="utf-8-sig")
            candidates = [line.strip()[:80] for line in raw.splitlines() if line.strip() and not line.strip().startswith("#")]
        except OSError:
            candidates = []
    if not candidates:
        candidates = list(DEFAULT_VIETNAMESE_BIOS)
    return r.choice(candidates)[:80]


def pick_random_avatar(avatars_dir: Path | None, rng: random.Random | None = None) -> Path | None:
    """Chọn ngẫu nhiên 1 ảnh đại diện hợp lệ trong thư mục avatars_dir."""
    if avatars_dir is None:
        return None
    folder = Path(avatars_dir)
    if not folder.is_dir():
        return None
    files = [
        p for p in folder.iterdir()
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in IMAGE_EXTENSIONS and p.stat().st_size > 0
    ]
    if not files:
        return None
    r = rng or random
    return r.choice(files)


def natural_sort_key(path: Path) -> tuple:
    parts = re.split(r"([0-9]+)", path.name.casefold())
    return tuple(int(part) if idx % 2 else part for idx, part in enumerate(parts))


def list_videos_in_folder(videos_dir: Path | None) -> list[Path]:
    """Lấy danh sách video hợp lệ theo thứ tự tự nhiên (1.mp4, 2.mp4, 10.mp4)."""
    if videos_dir is None:
        return []
    folder = Path(videos_dir)
    if not folder.is_dir():
        return []
    files = [
        p for p in folder.iterdir()
        if p.is_file() and not p.is_symlink() and p.suffix.lower() in VIDEO_EXTENSIONS and p.stat().st_size > 0
    ]
    files.sort(key=lambda p: (natural_sort_key(p), p.name.casefold(), p.name))
    return files


def pick_random_videos_in_folder(
    videos_dir: Path | None,
    count: int,
    rng: random.Random | None = None,
) -> list[Path]:
    """Chọn ngẫu nhiên tối đa `count` video hợp lệ trong thư mục (không trùng lặp)."""
    all_videos = list_videos_in_folder(videos_dir)
    if not all_videos or count <= 0:
        return []
    r = rng or random
    k = min(int(count), len(all_videos))
    return r.sample(all_videos, k)


_COUNT_SCALES = {
    "k": 1_000,
    "n": 1_000,
    "nghìn": 1_000,
    "ngàn": 1_000,
    "m": 1_000_000,
    "tr": 1_000_000,
    "triệu": 1_000_000,
    "b": 1_000_000_000,
    "tỷ": 1_000_000_000,
    "ty": 1_000_000_000,
    "t": 1_000_000_000_000,
}


def parse_tiktok_count(value: Any) -> int | None:
    """Chuẩn hóa số Follow / Tym hiển thị trên TikTok (vd: '0', '1,234', '12.5K', '1,2 Tr', '1.5 Tỷ')."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(round(value)) if value >= 0 else None

    text = re.sub(r"\s+", " ", str(value).replace("\u00a0", " ")).strip()
    if not text or text in {"-", "–", "—"} or "%" in text:
        return None

    m = re.search(
        r"(\d[\d\s.,]*)\s*(tỷ|ty|triệu|nghìn|ngàn|tr|k|m|b|n|t)?",
        text,
        re.IGNORECASE,
    )
    if m is None:
        return None

    num_str = re.sub(r"\s+", "", m.group(1)).strip(".,")
    if not num_str:
        return None
    suffix = (m.group(2) or "").lower()

    separators = num_str.count(",") + num_str.count(".")
    if separators > 1:
        parts = re.split(r"[.,]", num_str)
        last = parts[-1]
        if len(last) == 3 and not suffix:
            num_str = "".join(parts)
        elif len(last) == 3 and suffix:
            num_str = "".join(parts)
        else:
            num_str = "".join(parts[:-1]) + "." + last
    elif separators == 1:
        sep = "," if "," in num_str else "."
        left, right = num_str.split(sep)
        if len(right) == 3 and not suffix:
            num_str = left + right
        else:
            num_str = left + "." + right

    try:
        parsed = float(num_str)
    except ValueError:
        return None
    if suffix:
        parsed *= _COUNT_SCALES.get(suffix, 1)
    if parsed < 0:
        return None
    return int(round(parsed))


def wait_human_delay(
    min_seconds: float = DEFAULT_DELAY_RANGE[0],
    max_seconds: float = DEFAULT_DELAY_RANGE[1],
    *,
    reason: str = "",
    on_progress: Callable[[str], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> float:
    """Nghỉ ngẫu nhiên sau mỗi thao tác."""
    low = max(0.0, float(min_seconds))
    high = max(low, float(max_seconds))
    delay = random.uniform(low, high)
    if on_progress is not None and reason:
        on_progress(f"{reason} (nghỉ ngẫu nhiên {delay:.1f}s)...")
    if delay > 0:
        sleep_fn(delay)
    return delay


def wait_between_actions(
    min_seconds: float = DEFAULT_DELAY_RANGE[0],
    max_seconds: float = DEFAULT_DELAY_RANGE[1],
    *,
    action_done: str = "",
    next_action: str = "",
    on_progress: Callable[[str], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> float:
    """Nghỉ ngẫu nhiên giữa hai bước liên tiếp."""
    low = max(0.0, float(min_seconds))
    high = max(low, float(max_seconds))
    delay = random.uniform(low, high)
    if on_progress is not None:
        if action_done and next_action:
            on_progress(f"Xong [{action_done}]. Nghỉ ngẫu nhiên {delay:.1f}s trước khi sang [{next_action}]...")
        elif action_done:
            on_progress(f"Xong [{action_done}]. Nghỉ ngẫu nhiên {delay:.1f}s...")
        else:
            on_progress(f"Nghỉ ngẫu nhiên {delay:.1f}s trước khi sang bước tiếp theo...")
    if delay > 0:
        sleep_fn(delay)
    return delay


def dismiss_tiktok_popups(page: Any, *, allow_dialogs: bool = True) -> None:
    """Xử lý banner Cookie consent và lớp phủ hướng dẫn Joyride trước khi tương tác DOM."""
    try:
        page.evaluate(
            """(allowDialogs) => {
                // 1. Cookie banner (Shadow DOM trên TikTok)
                const banner = document.querySelector('tiktok-cookie-banner');
                if (banner && banner.shadowRoot) {
                    const btns = banner.shadowRoot.querySelectorAll('button');
                    if (btns.length > 0) {
                        btns[btns.length - 1].click();
                    }
                }
                // 2. Xóa lớp phủ hướng dẫn joyride
                const overlays = document.querySelectorAll(
                    '[data-test-id="overlay"], .react-joyride__overlay, [class*="joyride"]'
                );
                overlays.forEach(el => el.remove());

                // 3. Đóng các nút Got it / Đã hiểu ngoài modal chính
                if (allowDialogs) {
                    const labels = new Set(['got it', 'đã hiểu', 'ok, got it']);
                    for (const btn of document.querySelectorAll('button')) {
                        if (btn.closest('[role="dialog"]')) continue;
                        const rect = btn.getBoundingClientRect();
                        if (rect.width <= 0 || rect.height <= 0) continue;
                        const txt = (btn.innerText || btn.textContent || '').trim().toLowerCase();
                        if (labels.has(txt)) {
                            btn.click();
                        }
                    }
                }
            }""",
            allow_dialogs,
        )
    except Exception:
        pass


def capture_step_screenshot(ctx: "ActionContext", step_slug: str) -> Path | None:
    """Chụp ảnh màn hình lưu vết ở các bước quan trọng trên MuMuPlayer (hoặc ShardX)."""
    if not ctx.save_screenshots:
        return None
    safe_email = re.sub(r"[^a-zA-Z0-9._-]+", "_", ctx.account.email)[:36]
    folder = ctx.data_dir / "screenshots" / safe_email
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%H%M%S")
    out_path = folder / f"{stamp}_{step_slug}.png"

    if ctx.mumu_session is not None:
        saved = ctx.mumu_session.screenshot(out_path)
        if saved is not None:
            ctx.screenshots.append(saved)
            return saved
        return None

    if ctx.browser_session is None:
        return None
    try:
        page = ctx.browser_session.ensure_page()
        if page is None or page.is_closed():
            return None
        page.screenshot(path=str(out_path), full_page=False, timeout=10000)
        ctx.screenshots.append(out_path)
        return out_path
    except Exception:
        return None


@dataclass
class ActionContext:
    """Trạng thái truyền xuyên suốt qua các file hành động trong thư mục scripts/ (01 -> 08)."""

    account: TikTokAccountInput
    data_dir: Path
    profiles_root: Path

    # Proxy tĩnh qua LocalProxyRelay + adb reverse + global http_proxy riêng cho MuMuPlayer (giống 1.AutoregTik)
    proxy: ProxyConfig | None = None
    verify_proxy_ip: bool = True
    proxy_relay: LocalProxyRelay | None = None

    # Cấu hình MuMuPlayer 12 & APK TikTok Studio / TikTok
    mumu_controller: MuMuController | None = None
    template_vm_index: str = "0"
    delete_vm_after: bool = True
    randomize_device: bool = True
    boot_timeout: int = 120
    tiktok_studio_apk: Path | None = None
    tiktok_apk: Path | None = None

    # Cấu hình đổi Hồ sơ (Profile)
    enable_setup_profile: bool = True
    enable_change_avatar: bool = True
    avatars_dir: Path | None = None
    delete_avatar_after_use: bool = False
    enable_change_name: bool = True
    custom_display_name: str = ""
    enable_change_bio: bool = True
    bios_file: Path | None = None
    custom_bio: str = ""

    # Cấu hình Lên lịch đăng bài (TikTok Studio Native Schedule)
    enable_schedule_posts: bool = True
    random_video_order: bool = True
    videos_dir: Path | None = None
    videos_per_account: int = 3
    schedule_start_time: datetime | None = None
    interval_min_minutes: int = 25
    interval_max_minutes: int = 40
    default_hashtags: str = "#fyp #xuhuong"
    captions_file: Path | None = None
    move_scheduled_videos: bool = True

    # Khoảng chờ ngẫu nhiên sau thao tác và giữa các bước
    action_delay_range: tuple[float, float] = DEFAULT_DELAY_RANGE
    step_delay_range: tuple[float, float] = DEFAULT_DELAY_RANGE
    captcha_wait_timeout: float = 180.0
    otp_wait_seconds: float = 30.0
    otp_max_wait_seconds: float = 180.0
    headless: bool = False
    keep_browser_open: bool = False
    save_screenshots: bool = True

    # Phiên trình duyệt / MuMuPlayer & kết quả sinh ra trong quá trình chạy
    mumu_session: MuMuDeviceSession | None = None
    vm_index: str = ""
    vm_name: str = ""
    serial: str = ""
    device_spec: dict[str, str] = field(default_factory=dict)
    browser_session: ShardXBrowserSession | None = None
    shardx_profile_id: str = ""
    exit_ip: str = ""
    proxy_label: str = ""
    logged_in: bool = False
    needs_email_otp: bool = False
    otp_code: str = ""
    otp_sent_at: datetime | None = None
    otp_app_pid: str = ""
    last_login_at: str = ""
    detected_username: str = ""
    chosen_avatar: Path | None = None
    avatar_updated: bool = False
    new_display_name: str = ""
    name_updated: bool = False
    new_bio: str = ""
    bio_updated: bool = False
    followers_count: int | None = None
    likes_count: int | None = None
    stats_collected: bool = False
    had_error: bool = False
    scheduled_videos: list[dict[str, str]] = field(default_factory=list)
    screenshots: list[Path] = field(default_factory=list)
    last_stage: str = "00_khoi_tao"
    notes: list[str] = field(default_factory=list)

    # Callbacks & đồng bộ giao diện / Excel
    on_progress: Callable[[str], None] | None = None
    on_stage: Callable[[str, str], None] | None = None
    on_field_update: Callable[[dict[str, Any]], None] | None = None
    stop_event: Any = None
    soft_stop_event: Any = None
    force_delete_event: Any = None
    on_mumu_ready: Callable[[Any], None] | None = None
    sleep_fn: Callable[[float], None] = time.sleep

    def is_force_delete(self) -> bool:
        return bool(self.force_delete_event is not None and self.force_delete_event.is_set())

    def should_keep_vm_open(self) -> bool:
        if self.is_force_delete():
            return False
        return bool(self.keep_browser_open or (self.soft_stop_event is not None and self.soft_stop_event.is_set()))

    def progress(self, message: str) -> None:
        if self.on_progress is not None:
            self.on_progress(message)

    def emit_stage(self, stage_key: str, detail: str = "") -> None:
        self.last_stage = stage_key
        if self.on_stage is not None:
            self.on_stage(stage_key, detail)
        if detail:
            self.progress(f"[{stage_key}] {detail}")

    def emit_fields(self, fields: dict[str, Any]) -> None:
        if self.on_field_update is not None:
            self.on_field_update(fields)

    def human_pause(self, reason: str = "") -> float:
        low, high = self.action_delay_range
        return wait_human_delay(
            low,
            high,
            reason=reason,
            on_progress=self.on_progress if reason else None,
            sleep_fn=self.sleep_fn,
        )

    def check_cancelled(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise AutopostStepError("Đã nhận yêu cầu dừng từ người dùng.")
