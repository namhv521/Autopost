"""Bộ điều phối chạy tuần tự từng bước trong thư mục scripts/ với khoảng chờ ngẫu nhiên.

Học theo kiến trúc C:\\Su\\tools\\AutoregTik\\scripts\\pipeline.py:
  01_mo_shardx_va_gan_proxy
  02_vao_tiktok_va_dang_nhap
  03_lay_ma_otp_hotmail
  04_nhap_ma_otp_dang_nhap
  05_vao_profile_doi_avatar
  06_doi_ten_va_tieu_su
  07_len_lich_dang_bai
  08_dong_shardx_va_luu_ket_qua
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import importlib
import json
from pathlib import Path
import sys
import time
from typing import Callable

from autopost.accounts_reader import (
    AUTOREGTIK_DEFAULT_EXCEL,
    AutopostTracker,
    DEFAULT_CLONED_EXCEL_REL,
    TikTokAccountInput,
    clone_excel_from_autoregtik,
    read_accounts_file,
)
from autopost.browser.mumu_engine import MuMuController, MuMuEngineError
from autopost.browser.proxy_relay import LocalProxyRelay, ProxyConfig, parse_proxies_text
from scripts.context import DEFAULT_DELAY_RANGE, ActionContext, MuMuBlankScreenError, wait_between_actions

MAIN_ACTION_MODULES: tuple[str, ...] = (
    "01_mo_shardx_va_gan_proxy",
    "02_vao_tiktok_va_dang_nhap",
    "03_lay_ma_otp_hotmail",
    "04_nhap_ma_otp_dang_nhap",
    "05_vao_profile_doi_avatar",
    "06_doi_ten_va_tieu_su",
    "07_len_lich_dang_bai",
)
CLEANUP_ACTION_MODULE = "08_dong_shardx_va_luu_ket_qua"
ACTION_MODULES: tuple[str, ...] = (*MAIN_ACTION_MODULES, CLEANUP_ACTION_MODULE)


@dataclass(frozen=True)
class AccountRunResult:
    index: int
    email: str
    username: str
    succeeded: bool
    stage: str
    proxy_label: str
    shardx_profile_id: str
    otp_code: str
    new_display_name: str
    new_bio: str
    avatar_name: str
    scheduled_count: int
    schedule_summary: str
    error: str
    duration_seconds: float
    last_login_at: str = ""
    last_scheduled_date: str = ""
    followers_count: int | None = None
    likes_count: int | None = None


@dataclass(frozen=True)
class BatchRunReport:
    total: int
    succeeded: int
    failed: int
    results: tuple[AccountRunResult, ...]

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "results": [asdict(r) for r in self.results],
        }


def reload_action_scripts() -> None:
    """Nạp lại các module scripts/ (01 -> 08) đã cache trong RAM để nhận bản sửa mới trên ổ đĩa."""
    for module_name in ACTION_MODULES:
        full_name = f"scripts.{module_name}"
        mod = sys.modules.get(full_name)
        if mod is not None:
            try:
                importlib.reload(mod)
            except Exception:
                pass


def _load_action(module_name: str):
    return importlib.import_module(f"scripts.{module_name}")


def _append_log_line(path: Path | None, line: str) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line.rstrip("\r\n") + "\n")
    except OSError:
        pass


def run_account_pipeline(
    ctx: ActionContext,
    *,
    action_modules: tuple[str, ...] = MAIN_ACTION_MODULES,
    cleanup_module: str = CLEANUP_ACTION_MODULE,
    tracker: AutopostTracker | None = None,
    log_path: Path | None = None,
    on_tracker_updated: Callable[[], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ActionContext:
    """Chạy tuần tự các bước 01 đến 08 cho một tài khoản, nghỉ ngẫu nhiên giữa các bước."""
    ctx.sleep_fn = sleep_fn
    email = ctx.account.email

    orig_progress = ctx.on_progress

    def _logged_progress(msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        _append_log_line(log_path, f"[{stamp}] [{email}] {msg}")
        if orig_progress is not None:
            orig_progress(msg)

    ctx.on_progress = _logged_progress

    excel_write_failed = False

    def _write_tracker(**fields) -> None:
        nonlocal excel_write_failed
        if tracker is None:
            return
        _, excel_ok = tracker.upsert(email, **fields)
        if not excel_ok and not excel_write_failed:
            ctx.progress("Chưa ghi được Excel theo dõi hoặc báo cáo. Tiến độ đã lưu và sẽ xuất lại ở lần cập nhật kế tiếp.")
        excel_write_failed = not excel_ok
        if on_tracker_updated is not None:
            on_tracker_updated()

    def _sync_stage(stage_key: str, detail: str) -> None:
        _write_tracker(
            username=(ctx.detected_username or ctx.account.clean_handle) or None,
            status="Đang chạy",
            stage=stage_key,
            note=detail,
        )

    ctx.on_stage = _sync_stage
    ctx.on_field_update = lambda fields: _write_tracker(**fields)

    reg_line = ctx.account.clean_oauth_line or ctx.account.hotmail_oauth_line or ctx.account.raw_line
    _write_tracker(
        username=ctx.account.clean_handle or None,
        password=ctx.account.password,
        reg_line=reg_line,
        status="Đang chạy",
        stage="00_bat_dau",
        note="Bắt đầu xử lý trên nhân Chrome ShardX",
        completed_stage="",
    )

    min_step_delay, max_step_delay = ctx.step_delay_range
    cleanup_done = False
    retried_blank_screen = False

    try:
        total_steps = len(action_modules)
        idx = 0
        while idx < total_steps:
            ctx.check_cancelled()
            mod_name = action_modules[idx]
            mod = _load_action(mod_name)
            action_label = getattr(mod, "ACTION_NAME", mod_name)
            ctx.progress(f"▶ Chạy script [{action_label}]...")
            try:
                mod.run(ctx)
            except MuMuBlankScreenError as err:
                session = ctx.mumu_session
                if retried_blank_screen or session is None or idx != 3 or action_modules[:4] != MAIN_ACTION_MODULES[:4]:
                    raise
                ctx.check_cancelled()
                retried_blank_screen = True
                ctx.emit_stage(action_label, f"{err} Đang đóng MuMu để chạy lại tài khoản một lần.")
                session.close(on_progress=ctx.progress)
                if any(vm.index == session.vm_index and vm.is_started for vm in session.controller.list_vms()):
                    raise MuMuBlankScreenError(f"{err} Chưa tắt được MuMu để chạy lại.") from err
                ctx.mumu_session = None
                ctx.vm_index = ctx.vm_name = ctx.serial = ""
                ctx.needs_email_otp = False
                ctx.otp_sent_at = None
                ctx.otp_app_pid = ""
                ctx.emit_fields({"completed_stage": "", "otp_code": ""})
                idx = 0
                continue
            ctx.emit_fields({"completed_stage": action_label})

            next_name = action_modules[idx + 1] if (idx + 1) < total_steps else cleanup_module
            if min_step_delay > 0 or max_step_delay > 0:
                wait_between_actions(
                    min_step_delay,
                    max_step_delay,
                    action_done=action_label,
                    next_action=next_name,
                    on_progress=ctx.on_progress,
                    sleep_fn=sleep_fn,
                )
            idx += 1

        if cleanup_module:
            cleanup_mod = _load_action(cleanup_module)
            cleanup_label = getattr(cleanup_mod, "ACTION_NAME", cleanup_module)
            ctx.progress(f"▶ Chạy script [{cleanup_label}]...")
            cleanup_mod.run(ctx)
            cleanup_done = True

        summary_parts = []
        if ctx.avatar_updated and ctx.chosen_avatar:
            summary_parts.append(f"Avatar: {ctx.chosen_avatar.name}")
        if ctx.name_updated:
            summary_parts.append(f"Tên: {ctx.new_display_name}")
        if ctx.bio_updated:
            summary_parts.append("Đã đổi Bio")
        summary_parts.append(f"Hẹn lịch: {len(ctx.scheduled_videos)} video")
        if ctx.notes:
            summary_parts.extend(ctx.notes)
        done_note = " | ".join(summary_parts)

        if tracker is not None:
            final_fields = {
                "username": (ctx.detected_username or ctx.account.clean_handle) or None,
                "password": ctx.account.password,
                "reg_line": reg_line,
                "last_login_at": ctx.last_login_at or None,
                "followers_count": ctx.followers_count,
                "likes_count": ctx.likes_count,
                "status": "Hoàn tất",
                "stage": "08_hoan_tat",
                "note": done_note,
            }
            if ctx.scheduled_videos:
                final_fields["last_scheduled_count"] = len(ctx.scheduled_videos)
                final_fields["last_scheduled_date"] = ctx.scheduled_videos[-1]["scheduled_at"]
            _write_tracker(**final_fields)
            if not excel_write_failed:
                ctx.progress(f"📊 Đã xuất file Excel Report: {tracker.report_excel_path}")
        return ctx

    except Exception as err:
        ctx.had_error = True
        _write_tracker(
            username=(ctx.detected_username or ctx.account.clean_handle) or None,
            status="Lỗi",
            stage=ctx.last_stage,
            note=str(err),
        )
        raise
    finally:
        if not cleanup_done and cleanup_module and (ctx.mumu_session is not None or bool(ctx.vm_index) or ctx.browser_session is not None):
            try:
                cleanup_mod = _load_action(cleanup_module)
                cleanup_mod.run(ctx)
            except Exception:
                pass


def run_batch_pipeline(
    *,
    accounts: list[TikTokAccountInput],
    data_dir: Path,
    profiles_root: Path | None = None,
    proxies: list[ProxyConfig] | None = None,
    use_proxy: bool = True,
    verify_proxy_ip: bool = True,
    template_vm_index: str = "0",
    delete_vm_after: bool = True,
    randomize_device: bool = True,
    tiktok_studio_apk: Path | None = None,
    tiktok_apk: Path | None = None,
    enable_setup_profile: bool = True,
    enable_change_avatar: bool = True,
    avatars_dir: Path | None = None,
    delete_avatar_after_use: bool = False,
    enable_change_name: bool = True,
    enable_change_bio: bool = True,
    bios_file: Path | None = None,
    enable_schedule_posts: bool = True,
    random_video_order: bool = True,
    videos_dir: Path | None = None,
    videos_per_account: int = 3,
    schedule_start_time: datetime | None = None,
    interval_min_minutes: int = 25,
    interval_max_minutes: int = 40,
    default_hashtags: str = "#fyp #xuhuong",
    captions_file: Path | None = None,
    move_scheduled_videos: bool = True,
    action_delay_range: tuple[float, float] = DEFAULT_DELAY_RANGE,
    step_delay_range: tuple[float, float] = DEFAULT_DELAY_RANGE,
    keep_browser_open: bool = False,
    tracker: AutopostTracker | None = None,
    on_tracker_updated: Callable[[], None] | None = None,
    on_account_start: Callable[[TikTokAccountInput, int, int], None] | None = None,
    on_account_done: Callable[[AccountRunResult], None] | None = None,
    on_progress: Callable[[str], None] | None = None,
    stop_event=None,
    soft_stop_event=None,
    force_delete_event=None,
    on_mumu_ready: Callable[[Any], None] | None = None,
    on_proxy_relay_ready: Callable[[Any], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> BatchRunReport:
    """Chạy hàng loạt tài khoản TikTok bằng MuMuPlayer 12 + Local Proxy Relay (ADB reverse) + TikTok Studio APK."""
    if not accounts:
        raise ValueError("Danh sách tài khoản thỏa mãn điều kiện đang trống.")

    data_dir = Path(data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    prof_root = Path(profiles_root).resolve() if profiles_root is not None else (data_dir / "shardx_profiles")
    static_proxies = list(proxies or [])

    if use_proxy and not static_proxies:
        raise ValueError("Đã bật chế độ dùng Proxy tĩnh nhưng danh sách proxies.txt đang trống.")

    tpl_idx = str(template_vm_index or "0").strip()
    mumu_controller = MuMuController()
    tpl_vm = mumu_controller.get_vm_info(tpl_idx)
    if tpl_vm is None:
        raise MuMuEngineError(
            f"Không tìm thấy máy ảo mẫu MuMuPlayer #{tpl_idx}. Hãy mở MuMuPlayer và tạo/chọn đúng Template VM."
        )

    proxy_relay: LocalProxyRelay | None = None
    if use_proxy:
        proxy_relay = LocalProxyRelay(static_proxies[0], listen_port=0, always_relay=True).start()
        if on_progress:
            on_progress(
                f"Đã bật Local Proxy Relay cục bộ (127.0.0.1:{proxy_relay.port}) riêng cho MuMuPlayer "
                "(không dùng Proxifier/TunProxy, không ảnh hưởng Chrome)."
            )
        if on_proxy_relay_ready is not None:
            try:
                on_proxy_relay_ready(proxy_relay)
            except Exception:
                pass

    active_tracker = tracker or AutopostTracker(data_dir)
    log_path = data_dir / "run.log"
    completed_log = data_dir / "completed_accounts.txt"
    failed_log = data_dir / "failed_accounts.txt"

    results: list[AccountRunResult] = []
    total = len(accounts)

    try:
        for pos, account in enumerate(accounts, start=1):
            if stop_event is not None and stop_event.is_set():
                if on_progress:
                    on_progress("⏹ Đã dừng batch theo yêu cầu người dùng.")
                break

            if on_account_start is not None:
                try:
                    on_account_start(account, pos, total)
                except Exception:
                    pass

            assigned_proxy = static_proxies[(pos - 1) % len(static_proxies)] if (use_proxy and static_proxies) else None
            started_at = time.monotonic()

            def _prefixed_progress(msg: str, p: int = pos, t: int = total, em: str = account.email) -> None:
                if on_progress is not None:
                    on_progress(f"[{p}/{t} | {em}] {msg}")

            ctx = ActionContext(
                account=account,
                data_dir=data_dir,
                profiles_root=prof_root,
                proxy=assigned_proxy,
                verify_proxy_ip=verify_proxy_ip,
                proxy_relay=proxy_relay,
                mumu_controller=mumu_controller,
                template_vm_index=tpl_idx,
                delete_vm_after=delete_vm_after,
                randomize_device=randomize_device,
                tiktok_studio_apk=Path(tiktok_studio_apk) if tiktok_studio_apk else None,
                tiktok_apk=Path(tiktok_apk) if tiktok_apk else None,
                enable_setup_profile=enable_setup_profile,
                enable_change_avatar=bool(enable_setup_profile and enable_change_avatar),
                avatars_dir=avatars_dir,
                delete_avatar_after_use=delete_avatar_after_use,
                enable_change_name=bool(enable_setup_profile and enable_change_name),
                enable_change_bio=bool(enable_setup_profile and enable_change_bio),
                bios_file=bios_file,
                enable_schedule_posts=enable_schedule_posts,
                random_video_order=random_video_order,
                videos_dir=videos_dir,
                videos_per_account=videos_per_account,
                schedule_start_time=schedule_start_time,
                interval_min_minutes=interval_min_minutes,
                interval_max_minutes=interval_max_minutes,
                default_hashtags=default_hashtags,
                captions_file=captions_file,
                move_scheduled_videos=move_scheduled_videos,
                action_delay_range=action_delay_range,
                step_delay_range=step_delay_range,
                keep_browser_open=keep_browser_open,
                on_progress=_prefixed_progress,
                stop_event=stop_event,
                soft_stop_event=soft_stop_event,
                force_delete_event=force_delete_event,
                on_mumu_ready=on_mumu_ready,
                sleep_fn=sleep_fn,
            )

            try:
                run_account_pipeline(
                    ctx,
                    tracker=active_tracker,
                    log_path=log_path,
                    on_tracker_updated=on_tracker_updated,
                    sleep_fn=sleep_fn,
                )
                sched_summary = (
                    f"{ctx.scheduled_videos[0]['scheduled_at']} -> {ctx.scheduled_videos[-1]['scheduled_at']}"
                    if ctx.scheduled_videos
                    else ""
                )
                res = AccountRunResult(
                    index=pos,
                    email=account.email,
                    username=ctx.detected_username or account.clean_handle,
                    succeeded=True,
                    stage="08_hoan_tat",
                    proxy_label=ctx.proxy_label,
                    shardx_profile_id=ctx.shardx_profile_id,
                    otp_code=ctx.otp_code,
                    new_display_name=ctx.new_display_name,
                    new_bio=ctx.new_bio,
                    avatar_name=ctx.chosen_avatar.name if ctx.chosen_avatar else "",
                    scheduled_count=len(ctx.scheduled_videos),
                    schedule_summary=sched_summary,
                    error="",
                    duration_seconds=time.monotonic() - started_at,
                    last_login_at=ctx.last_login_at,
                    last_scheduled_date=ctx.scheduled_videos[-1]["scheduled_at"] if ctx.scheduled_videos else "",
                    followers_count=ctx.followers_count,
                    likes_count=ctx.likes_count,
                )
                _append_log_line(
                    completed_log,
                    f"{account.email}|{res.username}|{res.new_display_name}|scheduled={res.scheduled_count}|{res.proxy_label}",
                )
            except Exception as err:
                sched_summary = (
                    f"{ctx.scheduled_videos[0]['scheduled_at']} -> {ctx.scheduled_videos[-1]['scheduled_at']}"
                    if ctx.scheduled_videos
                    else ""
                )
                res = AccountRunResult(
                    index=pos,
                    email=account.email,
                    username=ctx.detected_username or account.clean_handle,
                    succeeded=False,
                    stage=ctx.last_stage,
                    proxy_label=ctx.proxy_label or (assigned_proxy.display_label if assigned_proxy else ""),
                    shardx_profile_id=ctx.shardx_profile_id,
                    otp_code=ctx.otp_code,
                    new_display_name=ctx.new_display_name,
                    new_bio=ctx.new_bio,
                    avatar_name=ctx.chosen_avatar.name if ctx.chosen_avatar else "",
                    scheduled_count=len(ctx.scheduled_videos),
                    schedule_summary=sched_summary,
                    error=str(err),
                    duration_seconds=time.monotonic() - started_at,
                    last_login_at=ctx.last_login_at,
                    last_scheduled_date=ctx.scheduled_videos[-1]["scheduled_at"] if ctx.scheduled_videos else "",
                    followers_count=ctx.followers_count,
                    likes_count=ctx.likes_count,
                )
                _prefixed_progress(f"❌ THẤT BẠI tại bước [{ctx.last_stage}]: {err}")
                _append_log_line(failed_log, account.raw_line or f"{account.email}\t{account.password}")

            results.append(res)
            if on_account_done is not None:
                try:
                    on_account_done(res)
                except Exception:
                    pass

            if pos < total and not (stop_event is not None and stop_event.is_set()):
                wait_between_actions(
                    action_delay_range[0],
                    action_delay_range[1],
                    action_done=f"Tài khoản {account.email}",
                    next_action=f"Tài khoản #{pos + 1}",
                    on_progress=on_progress,
                    sleep_fn=sleep_fn,
                )
    finally:
        keep_for_soft_stop = bool(
            soft_stop_event is not None
            and soft_stop_event.is_set()
            and not (force_delete_event is not None and force_delete_event.is_set())
        )
        if proxy_relay is not None:
            if keep_for_soft_stop:
                if on_progress:
                    on_progress(
                        "⏸ Giữ Local Proxy Relay cục bộ đang chạy để MuMuPlayer tạm dừng vẫn có mạng Proxy "
                        "(sẽ tự đóng khi bấm '⏹ Dừng hẳn & Xóa MuMu')."
                    )
            else:
                try:
                    proxy_relay.close()
                except Exception:
                    pass
                if on_proxy_relay_ready is not None:
                    try:
                        on_proxy_relay_ready(None)
                    except Exception:
                        pass

    ok_count = sum(1 for r in results if r.succeeded)
    return BatchRunReport(
        total=len(results),
        succeeded=ok_count,
        failed=len(results) - ok_count,
        results=tuple(results),
    )


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Autopost TikTok bằng nhân Chrome ShardX và Proxy tĩnh, có khoảng chờ giữa các thao tác."
    )
    parser.add_argument(
        "--accounts",
        default=str(DEFAULT_CLONED_EXCEL_REL),
        help="Đường dẫn file tài khoản Excel .xlsx / CSV / TSV (mặc định: input_accounts/accounts_tracker.xlsx).",
    )
    parser.add_argument(
        "--sync-autoregtik",
        action="store_true",
        help="Tự động clone mới nhất từ C:\\Su\\tools\\AutoregTik\\data\\accounts_tracker.xlsx về input_accounts/ trước khi chạy.",
    )
    parser.add_argument(
        "--include-completed",
        action="store_true",
        help="Chạy lại cả những tài khoản đã ở trạng thái 'Hoàn tất' trong autopost_tracker.xlsx.",
    )
    parser.add_argument("--proxies", default="proxies.txt", help="Đường dẫn file proxy tĩnh proxies.txt.")
    parser.add_argument("--no-proxy", action="store_true", help="Chạy mạng trực tiếp không gắn proxy tĩnh.")
    parser.add_argument("--no-verify-ip", action="store_true", help="Bỏ qua bước kiểm tra IP thoát của proxy.")
    parser.add_argument("--avatars-dir", default="data/avatars", help="Thư mục ảnh đại diện ngẫu nhiên.")
    parser.add_argument("--bios-file", default="data/bios.txt", help="File danh sách tiểu sử tiếng Việt.")
    parser.add_argument("--videos-dir", default="data/videos", help="Thư mục chứa video cần lên lịch.")
    parser.add_argument("--videos-per-account", type=int, default=3, help="Số video lên lịch mỗi tài khoản (mặc định: 3).")
    parser.add_argument("--start-time", default="", help="Giờ hẹn bài đầu tiên DD/MM/YYYY HH:MM (bỏ trống = hiện tại + 30 phút).")
    parser.add_argument("--interval-min", type=int, default=25, help="Khoảng cách tối thiểu giữa 2 bài (phút).")
    parser.add_argument("--interval-max", type=int, default=40, help="Khoảng cách tối đa giữa 2 bài (phút).")
    parser.add_argument("--hashtags", default="#fyp #xuhuong", help="Hashtag mặc định.")
    parser.add_argument("--delay-min", type=float, default=DEFAULT_DELAY_RANGE[0], help="Độ trễ ngẫu nhiên tối thiểu sau mỗi thao tác (giây, mặc định %(default)s).")
    parser.add_argument("--delay-max", type=float, default=DEFAULT_DELAY_RANGE[1], help="Độ trễ ngẫu nhiên tối đa sau mỗi thao tác (giây, mặc định %(default)s).")
    parser.add_argument("--limit", type=int, default=0, help="Giới hạn số tài khoản chạy (0 = tất cả).")
    parser.add_argument("--template-vm", default="0", help="Chỉ số Template VM MuMuPlayer (mặc định: 0).")
    parser.add_argument("--studio-apk", default="", help="Đường dẫn file APK/XAPK TikTok Studio.")
    parser.add_argument("--tiktok-apk", default="", help="Đường dẫn file APK/XAPK TikTok (dự phòng).")
    parser.add_argument("--keep-vm", action="store_true", help="Không xóa máy ảo MuMu tạm sau khi xong.")
    parser.add_argument("--keep-open", action="store_true", help="Giữ máy ảo MuMu mở sau khi xong.")
    parser.add_argument("--keep-profile", action="store_true", help="Giữ nguyên Profile hiện tại (không đổi Avatar, Tên, Bio).")
    parser.add_argument("--sequential-videos", action="store_true", help="Lấy video theo thứ tự thay vì chọn ngẫu nhiên.")
    parser.add_argument("--skip-avatar", action="store_true", help="Bỏ qua bước thay ảnh đại diện.")
    parser.add_argument("--skip-name", action="store_true", help="Bỏ qua bước đổi tên tiếng Việt.")
    parser.add_argument("--skip-bio", action="store_true", help="Bỏ qua bước đổi tiểu sử.")
    parser.add_argument("--skip-schedule", action="store_true", help="Chỉ đăng nhập & sửa Profile, chưa lên lịch video.")
    parser.add_argument("--keep-videos", action="store_true", help="Không di chuyển video đã lên lịch vào _scheduled/.")
    parser.add_argument("--report-json", default="", help="Đường dẫn lưu báo cáo JSON.")
    args = parser.parse_args(argv)

    workspace_root = Path.cwd().resolve()
    if args.sync_autoregtik or (
        Path(args.accounts) == DEFAULT_CLONED_EXCEL_REL
        and not (workspace_root / DEFAULT_CLONED_EXCEL_REL).exists()
        and AUTOREGTIK_DEFAULT_EXCEL.is_file()
    ):
        cloned = clone_excel_from_autoregtik(workspace_root, AUTOREGTIK_DEFAULT_EXCEL)
        print(f"[CLONE EXCEL] Đã cập nhật file tài khoản vào: {cloned}")

    accounts, skipped = read_accounts_file(Path(args.accounts))
    for reason in skipped:
        print(f"[BỎ QUA] {reason}")

    data_dir = Path("data").resolve()
    tracker = AutopostTracker(data_dir)
    if not args.include_completed:
        accounts, skipped_done, skipped_err = tracker.filter_runnable_accounts(accounts)
        if skipped_done:
            print(f"[TIẾP TỤC] Bỏ qua {len(skipped_done)} tài khoản đã chạy Hoàn tất trước đó.")
        if skipped_err:
            print(f"[TIẾP TỤC] Bỏ qua {len(skipped_err)} tài khoản đang Lỗi (xóa trong Tracker/Tab 3 nếu muốn chạy lại).")

    if not accounts:
        print("[LỖI] Không còn dòng tài khoản nào thỏa mãn cần xử lý.")
        return 1
    if args.limit > 0:
        accounts = accounts[: args.limit]

    proxies: list[ProxyConfig] = []
    if not args.no_proxy:
        p_path = Path(args.proxies)
        if not p_path.is_file():
            print(f"[LỖI] Không tìm thấy file proxy tĩnh: {p_path} (dùng --no-proxy nếu muốn chạy mạng gốc).")
            return 1
        proxies = parse_proxies_text(p_path.read_text(encoding="utf-8-sig"))

    start_dt: datetime | None = None
    if args.start_time.strip():
        try:
            start_dt = datetime.strptime(args.start_time.strip(), "%d/%m/%Y %H:%M")
        except ValueError:
            print("[LỖI] Định dạng --start-time phải là 'DD/MM/YYYY HH:MM'.")
            return 1

    report = run_batch_pipeline(
        accounts=accounts,
        data_dir=data_dir,
        tracker=tracker,
        proxies=proxies,
        use_proxy=not args.no_proxy,
        verify_proxy_ip=not args.no_verify_ip,
        template_vm_index=args.template_vm,
        delete_vm_after=not args.keep_vm,
        tiktok_studio_apk=Path(args.studio_apk) if args.studio_apk.strip() else None,
        tiktok_apk=Path(args.tiktok_apk) if args.tiktok_apk.strip() else None,
        enable_setup_profile=not args.keep_profile,
        enable_change_avatar=not args.skip_avatar,
        avatars_dir=Path(args.avatars_dir).resolve(),
        enable_change_name=not args.skip_name,
        enable_change_bio=not args.skip_bio,
        bios_file=Path(args.bios_file).resolve(),
        enable_schedule_posts=not args.skip_schedule,
        random_video_order=not args.sequential_videos,
        videos_dir=Path(args.videos_dir).resolve(),
        videos_per_account=args.videos_per_account,
        schedule_start_time=start_dt,
        interval_min_minutes=args.interval_min,
        interval_max_minutes=args.interval_max,
        default_hashtags=args.hashtags,
        move_scheduled_videos=not args.keep_videos,
        action_delay_range=(args.delay_min, args.delay_max),
        step_delay_range=(args.delay_min, args.delay_max),
        keep_browser_open=args.keep_open,
        on_progress=print,
    )
    if args.report_json:
        out_p = Path(args.report_json).resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"=== KẾT QUẢ AUTOPOST SHARDX === Tổng: {report.total} | "
        f"Thành công: {report.succeeded} | Thất bại: {report.failed}"
    )
    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_cli_main())
