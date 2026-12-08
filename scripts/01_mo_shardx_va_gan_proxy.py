"""Hành động 01: Clone & mở MuMuPlayer 12, gắn Proxy qua LocalProxyRelay + ADB reverse và cài APK TikTok Studio / TikTok."""

from __future__ import annotations

from pathlib import Path

from autopost.browser.mumu_engine import (
    DEFAULT_AUTOREGTIK_XAPK,
    MuMuController,
    MuMuDeviceSession,
    MuMuEngineError,
    TIKTOK_ASIA_PACKAGE,
    TIKTOK_GLOBAL_PACKAGE,
    TIKTOK_STUDIO_PACKAGE,
)
from autopost.browser.proxy_relay import LocalProxyRelay
from scripts.context import ActionContext, AutopostStepError, capture_step_screenshot

ACTION_NAME = "01_mo_shardx_va_gan_proxy"


def _resolve_existing_pkg(
    controller: MuMuController,
    serial: str,
    candidates: tuple[str, ...],
) -> str:
    for pkg in candidates:
        if controller.is_package_installed(serial, pkg):
            return pkg
    return ""


def run(ctx: ActionContext) -> ActionContext:
    """Clone máy ảo sạch từ Template VM (#0), mở MuMuPlayer, gắn proxy qua LocalProxyRelay + ADB reverse và cài APK TikTok Studio."""
    ctx.check_cancelled()
    ctx.emit_stage(ACTION_NAME, f"Khởi tạo MuMuPlayer 12 & Local Proxy Relay (ADB reverse) cho {ctx.account.email}")

    try:
        controller = ctx.mumu_controller or MuMuController()
        ctx.mumu_controller = controller

        tpl_idx = str(ctx.template_vm_index or "0").strip()
        vm_index, spec = controller.clone_template_vm(
            tpl_idx,
            randomize_device=ctx.randomize_device,
            on_progress=ctx.on_progress,
        )
        ctx.vm_index = vm_index
        ctx.device_spec = dict(spec or {})
        if ctx.on_mumu_ready is not None:
            try:
                ctx.on_mumu_ready(
                    {
                        "controller": controller,
                        "vm_index": vm_index,
                        "template_index": tpl_idx,
                        "session": None,
                    }
                )
            except Exception:
                pass

        serial, vm_name = controller.ensure_vm_running(
            vm_index,
            timeout=ctx.boot_timeout,
            on_progress=ctx.on_progress,
        )
        ctx.vm_name = vm_name
        ctx.serial = serial
        ctx.shardx_profile_id = f"MuMu #{vm_index} ({vm_name})"

        ctx.check_cancelled()
        if controller.disable_play_store_updates(serial):
            ctx.progress(f"Đã tắt CH Play trên MuMu #{vm_index} trước khi mở TikTok Studio.")
        else:
            ctx.progress(f"CH Play đã tắt hoặc không có trên MuMu #{vm_index}.")

        exit_ip = ""
        if ctx.proxy is not None:
            relay = ctx.proxy_relay
            if relay is None:
                relay = LocalProxyRelay(ctx.proxy, listen_port=0, always_relay=True).start()
                ctx.proxy_relay = relay
            else:
                relay.set_upstream(ctx.proxy)
                if not relay.is_running:
                    relay.start()
            assert relay.port is not None

            exit_ip = controller.attach_local_relay_proxy(
                serial,
                relay.port,
                ctx.proxy,
                verify_ip=ctx.verify_proxy_ip,
                relay=relay,
                on_progress=ctx.on_progress,
            )
            ctx.exit_ip = exit_ip
            ctx.proxy_label = (
                f"{ctx.proxy.display_label} | IP: {exit_ip} (MuMu #{vm_index})"
                if exit_ip
                else f"{ctx.proxy.display_label} (MuMu #{vm_index})"
            )
        else:
            controller.detach_local_relay_proxy(serial)
            ctx.proxy_label = f"Mạng gốc (MuMu #{vm_index})"

        # Kiểm tra / truyền APK TikTok Studio & APK TikTok vào MuMuPlayer
        cache_root = ctx.data_dir / "apk_cache"
        studio_pkg = _resolve_existing_pkg(controller, serial, (TIKTOK_STUDIO_PACKAGE,))
        if studio_pkg:
            ctx.progress(
                f"✅ Đã có sẵn TikTok Studio ({studio_pkg}) từ Template VM #{tpl_idx} "
                "-> dùng luôn không cần cài lại APK (đã random thông số thiết bị mới)."
            )
        elif ctx.tiktok_studio_apk is not None and Path(ctx.tiktok_studio_apk).is_file():
            studio_pkg = controller.install_apk_or_xapk(
                serial,
                Path(ctx.tiktok_studio_apk),
                cache_root,
                default_package=TIKTOK_STUDIO_PACKAGE,
                on_progress=ctx.on_progress,
            )
        else:
            # Tự tìm file *studio*.apk/.xapk trong data/apk nếu người dùng đặt sẵn
            apk_dir = ctx.data_dir / "apk"
            if apk_dir.is_dir():
                found_studio = next(
                    (
                        p
                        for p in sorted(apk_dir.iterdir())
                        if p.is_file()
                        and p.suffix.lower() in (".apk", ".xapk", ".apkm")
                        and "studio" in p.name.lower()
                    ),
                    None,
                )
                if found_studio is not None:
                    studio_pkg = controller.install_apk_or_xapk(
                        serial,
                        found_studio,
                        cache_root,
                        default_package=TIKTOK_STUDIO_PACKAGE,
                        on_progress=ctx.on_progress,
                    )

        tiktok_pkg = _resolve_existing_pkg(controller, serial, (TIKTOK_ASIA_PACKAGE, TIKTOK_GLOBAL_PACKAGE))
        if not studio_pkg and not tiktok_pkg:
            candidate_tt = ctx.tiktok_apk
            if candidate_tt is None or not Path(candidate_tt).is_file():
                if DEFAULT_AUTOREGTIK_XAPK.is_file():
                    candidate_tt = DEFAULT_AUTOREGTIK_XAPK
            if candidate_tt is not None and Path(candidate_tt).is_file():
                tiktok_pkg = controller.install_apk_or_xapk(
                    serial,
                    Path(candidate_tt),
                    cache_root,
                    default_package=TIKTOK_ASIA_PACKAGE,
                    on_progress=ctx.on_progress,
                )

        if not studio_pkg and not tiktok_pkg:
            raise AutopostStepError(
                "Chưa có APK TikTok Studio hoặc TikTok nào trong MuMuPlayer. "
                "Hãy chọn file APK TikTok Studio (hoặc TikTok) ở Tab 1 hoặc cài sẵn trên Template VM."
            )

        session = MuMuDeviceSession(
            controller=controller,
            vm_index=vm_index,
            vm_name=vm_name,
            serial=serial,
            template_index=tpl_idx,
            delete_vm_after=ctx.delete_vm_after,
            device_spec=ctx.device_spec,
            studio_package=studio_pkg,
            tiktok_package=tiktok_pkg,
            active_package=studio_pkg or tiktok_pkg,
            exit_ip=exit_ip,
            proxy_relay=ctx.proxy_relay,
        )
        session.connect_u2()
        ctx.mumu_session = session
        if ctx.on_mumu_ready is not None:
            try:
                ctx.on_mumu_ready(
                    {
                        "controller": controller,
                        "vm_index": vm_index,
                        "template_index": tpl_idx,
                        "session": session,
                    }
                )
            except Exception:
                pass

        ctx.emit_fields(
            {
                "shardx_profile_id": ctx.shardx_profile_id,
                "proxy": ctx.proxy_label,
            }
        )
        capture_step_screenshot(ctx, "01_mumu_ready")
        ctx.progress(
            f"MuMu #{vm_index} sẵn sàng | Proxy: {ctx.proxy_label} | "
            f"Studio={studio_pkg or 'chưa có'} | TikTok={tiktok_pkg or 'chưa có'}"
        )
        return ctx

    except MuMuEngineError as err:
        raise AutopostStepError(str(err)) from err
