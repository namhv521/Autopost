"""ShardX Chromium anti-detect browser launcher + CDP automation session.

Uses ONLY the locally installed ShardX Chromium core (`shardx` SDK) — no GPMLogin.
Supports isolated persistent profiles per TikTok account and static proxies via LocalProxyRelay.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Callable

from autopost.browser.proxy_relay import (
    LocalProxyRelay,
    PROXY_BYPASS_DEFAULT,
    ProxyConfig,
)


class ShardXEngineError(RuntimeError):
    """User-facing error raised when ShardX Chromium fails to launch or connect."""


def sanitize_profile_folder_name(email_or_key: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (email_or_key or "").strip().lower()).strip("_.")
    digest = hashlib.sha1((email_or_key or "default").strip().lower().encode("utf-8")).hexdigest()[:10]
    prefix = cleaned[:28] if cleaned else "account"
    return f"{prefix}_{digest}"


def disable_chrome_password_bubble(user_data_dir: Path) -> None:
    """Disable Chrome's 'Save password?' prompt inside the ShardX user-data-dir."""
    prefs_path = Path(user_data_dir) / "Default" / "Preferences"
    try:
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {}
        if prefs_path.is_file():
            loaded = json.loads(prefs_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        data["credentials_enable_service"] = False
        profile_section = data.get("profile")
        if not isinstance(profile_section, dict):
            profile_section = {}
            data["profile"] = profile_section
        profile_section["password_manager_enabled"] = False
        profile_section["password_manager_leak_detection"] = False
        prefs_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass


def get_installed_shardx_binary() -> Path:
    """Return the path to the locally installed ShardX chrome.exe."""
    try:
        from shardx import ShardX
    except ImportError as err:
        raise ShardXEngineError(
            "Chưa cài đặt thư viện shardx trên máy. Hãy chạy: python -m pip install shardx"
        ) from err
    sdk = ShardX()
    return sdk.runtime.binary_path


@dataclass
class ShardXBrowserSession:
    """Active ShardX Chromium session attached over CDP via Patchright/Playwright."""

    profile_id: str
    profile_dir: Path
    cdp_url: str
    process: subprocess.Popen | None
    proxy: ProxyConfig | None
    relay: LocalProxyRelay | None
    shard_session: Any
    playwright_cm: Any = None
    browser: Any = None
    context: Any = None
    page: Any = None
    exit_ip: str = ""
    _closed: bool = False

    def ensure_page(self) -> Any:
        """Return an active page in the ShardX browser context, creating one if needed."""
        if self.page is not None:
            try:
                if not self.page.is_closed():
                    return self.page
            except Exception:
                pass
        if self.context is None and self.browser is not None:
            contexts = self.browser.contexts
            self.context = contexts[0] if contexts else self.browser.new_context()
        if self.context is not None:
            pages = [p for p in self.context.pages if not p.is_closed()]
            self.page = pages[0] if pages else self.context.new_page()
        return self.page

    def check_exit_ip(self, timeout_ms: int = 20000) -> str:
        """Verify exit IP inside the ShardX Chromium session using lightweight IP endpoints."""
        page = self.ensure_page()
        endpoints = (
            "https://api.ipify.org?format=json",
            "https://ipv4.icanhazip.com",
            "https://ifconfig.me/ip",
        )
        for url in endpoints:
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                if resp is None or resp.status >= 400:
                    continue
                body = (page.locator("body").inner_text(timeout=5000) or "").strip()
                if body.startswith("{"):
                    parsed = json.loads(body)
                    ip = str(parsed.get("ip") or "").strip()
                else:
                    ip = body.splitlines()[0].strip() if body else ""
                if ip and re.fullmatch(r"[0-9a-fA-F:.]{3,45}", ip):
                    self.exit_ip = ip
                    return ip
            except Exception:
                continue
        return ""

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.browser is not None:
                try:
                    self.browser.close()
                except Exception:
                    pass
            if self.playwright_cm is not None:
                try:
                    self.playwright_cm.stop()
                except Exception:
                    pass
        finally:
            try:
                if self.shard_session is not None:
                    self.shard_session.stop()
            except Exception:
                pass
            if self.relay is not None:
                try:
                    self.relay.close()
                except Exception:
                    pass


def launch_shardx_browser(
    *,
    profiles_root: Path,
    account_key: str,
    proxy: ProxyConfig | None = None,
    existing_profile_id: str = "",
    headless: bool = False,
    attach_playwright: bool = True,
    on_progress: Callable[[str], None] | None = None,
) -> ShardXBrowserSession:
    """Launch ShardX Chromium anti-detect core with static proxy & persistent profile."""
    try:
        from shardx import ShardX
    except ImportError as err:
        raise ShardXEngineError(
            "Chưa cài đặt ShardX SDK (`shardx`). Hãy chạy: python -m pip install shardx"
        ) from err

    profiles_root = Path(profiles_root).resolve()
    profiles_root.mkdir(parents=True, exist_ok=True)
    account_profile_base = profiles_root / sanitize_profile_folder_name(account_key)
    account_profile_base.mkdir(parents=True, exist_ok=True)

    sdk = ShardX(profiles_dir=str(profiles_root / "_shardx_meta"))
    # Sử dụng trực tiếp nhân Chrome ShardX đã có sẵn trên máy (không tự tải lại 200MB khi khởi chạy)
    if sdk.runtime.installed and any(sdk.runtime.fingerprints_dir.glob("*.json")):
        try:
            sdk.runtime._stay_on_installed(sdk.runtime._load_manifest())
            sdk.runtime._checked_in_process = True
        except Exception:
            pass

    if on_progress:
        bin_path = sdk.runtime.binary_path
        if bin_path.exists():
            on_progress(f"Đang khởi tạo nhân Chrome ShardX có sẵn ({bin_path})...")
        else:
            on_progress("Đang chuẩn bị nhân Chrome ShardX...")

    id_marker = account_profile_base / ".shardx_profile_id"
    saved_id = (existing_profile_id or "").strip()
    if not saved_id and id_marker.is_file():
        try:
            saved_id = id_marker.read_text(encoding="utf-8").strip()
        except OSError:
            saved_id = ""

    profile_obj = None
    if saved_id:
        try:
            profile_obj = sdk.open_profile(saved_id)
        except Exception:
            profile_obj = None

    if profile_obj is None:
        profile_obj = sdk.create_profile(platform="Windows")
        profile_obj.set_noise("canvas", "audio", "webgl", "fonts")
        cfg = getattr(profile_obj, "config", None)
        if isinstance(cfg, dict):
            cfg["timezone"] = "auto"
            nav = cfg.setdefault("navigator", {})
            if isinstance(nav, dict):
                nav["language"] = "auto"
            cfg["geolocation"] = {"mode": "auto"}
        sdk.save_profile(profile_obj)
    else:
        cfg = getattr(profile_obj, "config", None)
        if isinstance(cfg, dict):
            cfg["timezone"] = "auto"
            nav = cfg.setdefault("navigator", {})
            if isinstance(nav, dict):
                nav["language"] = "auto"
            cfg["geolocation"] = {"mode": "auto"}

    try:
        id_marker.write_text(profile_obj.id, encoding="utf-8")
    except OSError:
        pass

    # Pre-configure Chrome preferences to suppress password save popups
    udd_target = account_profile_base / profile_obj.id
    disable_chrome_password_bubble(udd_target)

    relay: LocalProxyRelay | None = None
    proxy_url: str | None = None
    if proxy is not None:
        if proxy.requires_relay:
            relay = LocalProxyRelay(proxy)
            relay.start()
            proxy_url = relay.chrome_proxy_server
        else:
            proxy_url = proxy.to_shardx_url()

    extra_args = [
        "--no-default-browser-check",
        "--disable-notifications",
    ]
    if proxy_url:
        extra_args.append(f"--proxy-bypass-list={PROXY_BYPASS_DEFAULT}")

    try:
        if on_progress:
            proxy_note = f" với proxy tĩnh {proxy.display_label}" if proxy else " (mạng trực tiếp)"
            on_progress(f"Đang mở trình duyệt ShardX (profile {profile_obj.id[:8]}){proxy_note}...")
        shard_sess = sdk.launch(
            profile_obj,
            proxy=proxy_url,
            cdp=True,
            headless=headless,
            hide_profile_name=True,
            user_data_dir=account_profile_base,
            extra_args=extra_args,
        )
    except Exception as err:
        if relay is not None:
            relay.close()
        raise ShardXEngineError(f"Không khởi chạy được nhân Chrome ShardX: {err}") from err

    if not shard_sess.cdp_url:
        shard_sess.stop()
        if relay is not None:
            relay.close()
        raise ShardXEngineError("ShardX đã mở nhưng không trả về cổng điều khiển CDP.")

    if not attach_playwright:
        return ShardXBrowserSession(
            profile_id=profile_obj.id,
            profile_dir=shard_sess.user_data_dir,
            cdp_url=shard_sess.cdp_url,
            process=shard_sess.process,
            proxy=proxy,
            relay=relay,
            shard_session=shard_sess,
        )

    pw = None
    try:
        try:
            from patchright.sync_api import sync_playwright
        except ImportError:
            from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        browser = pw.chromium.connect_over_cdp(shard_sess.cdp_url)
        contexts = browser.contexts
        context = contexts[0] if contexts else browser.new_context()
        pages = [p for p in context.pages if not p.is_closed()]
        page = pages[0] if pages else context.new_page()
    except Exception as err:
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass
        shard_sess.stop()
        if relay is not None:
            relay.close()
        raise ShardXEngineError(f"Không kết nối được CDP vào nhân Chrome ShardX: {err}") from err

    return ShardXBrowserSession(
        profile_id=profile_obj.id,
        profile_dir=shard_sess.user_data_dir,
        cdp_url=shard_sess.cdp_url,
        process=shard_sess.process,
        proxy=proxy,
        relay=relay,
        shard_session=shard_sess,
        playwright_cm=pw,
        browser=browser,
        context=context,
        page=page,
    )
