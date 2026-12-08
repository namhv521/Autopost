"""Hành động 08: Thu thập Follow/Tym hiện tại trên MuMuPlayer, dọn dẹp & đóng/xóa máy ảo tạm."""

from __future__ import annotations

import importlib

from autopost.browser.mumu_engine import extract_android_profile_stats
from scripts.context import ActionContext, capture_step_screenshot, parse_tiktok_count

ACTION_NAME = "08_dong_shardx_va_luu_ket_qua"

_avatar_mod = importlib.import_module("scripts.05_vao_profile_doi_avatar")
navigate_to_android_profile = _avatar_mod.navigate_to_android_profile


def collect_android_profile_stats(ctx: ActionContext) -> dict[str, int | str | None]:
    """Đọc tổng số Follow & Tym hiện tại từ màn hình Profile / TikTok Studio trên MuMuPlayer."""
    session = ctx.mumu_session
    if session is None:
        return {"username": ctx.detected_username, "followers": None, "likes": None}

    navigate_to_android_profile(ctx, session)
    nodes = session.dump_nodes()
    raw = extract_android_profile_stats(nodes)

    found_username = raw.get("username") or ctx.detected_username or ctx.account.clean_handle
    followers = parse_tiktok_count(raw.get("followers_raw"))
    likes = parse_tiktok_count(raw.get("likes_raw"))

    if found_username and not ctx.detected_username:
        ctx.detected_username = found_username
    ctx.followers_count = followers
    ctx.likes_count = likes
    ctx.stats_collected = True

    fields: dict[str, object] = {}
    if ctx.detected_username:
        fields["username"] = ctx.detected_username
    if followers is not None:
        fields["followers_count"] = followers
    if likes is not None:
        fields["likes_count"] = likes
    if fields:
        ctx.emit_fields(fields)

    capture_step_screenshot(ctx, "08_profile_stats")
    ctx.progress(
        f"Đã thu thập chỉ số kênh {ctx.detected_username or ctx.account.email}: "
        f"Follow = {followers if followers is not None else 'N/A'} | "
        f"Tym = {likes if likes is not None else 'N/A'}"
    )
    return {
        "username": ctx.detected_username,
        "followers": followers,
        "likes": likes,
    }


def run(ctx: ActionContext) -> ActionContext:
    """Thu thập Follow/Tym hiện tại nếu thành công, rồi tắt & xóa máy ảo tạm MuMuPlayer."""
    if ctx.had_error:
        ctx.progress(f"[{ACTION_NAME}] Đang dọn dẹp máy ảo MuMuPlayer sau lỗi ở bước [{ctx.last_stage}]...")
    else:
        ctx.emit_stage(ACTION_NAME, "Đang thu thập chỉ số Follow/Tym & dọn dẹp máy ảo MuMuPlayer")

    stop_requested = bool(ctx.stop_event is not None and ctx.stop_event.is_set())
    keep_open = ctx.should_keep_vm_open()
    force_delete = ctx.is_force_delete()

    if ctx.logged_in and not ctx.had_error and not stop_requested and ctx.mumu_session is not None and not ctx.stats_collected:
        try:
            collect_android_profile_stats(ctx)
        except Exception as err:
            warn = f"Không đọc được Follow/Tym trên MuMuPlayer: {err}"
            ctx.notes.append(warn)
            ctx.progress(f"⚠️ {warn}")

    if ctx.mumu_session is not None:
        try:
            ctx.mumu_session.close(keep_open=keep_open, force_delete=force_delete, on_progress=ctx.progress)
        finally:
            if not keep_open:
                ctx.mumu_session = None
                ctx.vm_index = ""
                if ctx.on_mumu_ready is not None:
                    try:
                        ctx.on_mumu_ready(None)
                    except Exception:
                        pass
    elif ctx.vm_index and ctx.mumu_controller is not None:
        if keep_open:
            ctx.progress(f"Giữ máy ảo MuMuPlayer #{ctx.vm_index} mở theo yêu cầu người dùng.")
        else:
            tpl = str(ctx.template_vm_index or "0").strip()
            vm_idx_str = str(ctx.vm_index).strip()
            if (ctx.delete_vm_after or force_delete) and vm_idx_str and vm_idx_str != tpl:
                ctx.mumu_controller.shutdown_and_delete_vm(vm_idx_str, on_progress=ctx.progress)
            elif vm_idx_str:
                ctx.mumu_controller.shutdown_vm(vm_idx_str, on_progress=ctx.progress)
            ctx.vm_index = ""
            if ctx.on_mumu_ready is not None:
                try:
                    ctx.on_mumu_ready(None)
                except Exception:
                    pass

    if ctx.browser_session is not None:
        if not keep_open:
            try:
                ctx.browser_session.close()
            finally:
                ctx.browser_session = None
    return ctx
