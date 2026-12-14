"""MuMuPlayer 12 lifecycle, ADB + uiautomator2 control, APK/XAPK installer, and XML UI helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import random
import re
import subprocess
import time
from typing import Any, Callable
import xml.etree.ElementTree as ET
import zipfile

from autopost.browser.proxy_relay import LocalProxyRelay, ProxyConfig

TIKTOK_STUDIO_PACKAGE = "com.ss.android.tt.creator"
TIKTOK_ASIA_PACKAGE = "com.ss.android.ugc.trill"
TIKTOK_GLOBAL_PACKAGE = "com.zhiliaoapp.musically"
DEFAULT_AUTOREGTIK_XAPK = Path(r"C:\Su\tools\1.AutoregTik\apk\TikTok_37.5.22_APKPure.xapk")

MUMU_MANAGER_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe"),
    Path(r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\MuMuManager.exe"),
    Path(r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\MuMuManager.exe"),
    Path(r"D:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe"),
    Path(r"D:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\MuMuManager.exe"),
)

_SKIP_LANG_SUFFIXES: tuple[str, ...] = (
    ".de.apk",
    ".it.apk",
    ".ko.apk",
    ".km.apk",
    ".fil.apk",
    ".in.apk",
    ".th.apk",
)

DEVICE_PROFILES: tuple[tuple[str, str, str], ...] = (
    ("samsung", "SM-G991B", "samsung"),
    ("samsung", "SM-S908E", "samsung"),
    ("samsung", "SM-A546E", "samsung"),
    ("Xiaomi", "2201116SG", "xiaomi"),
    ("Xiaomi", "23049PCD8G", "poco"),
    ("OPPO", "CPH2449", "oppo"),
    ("vivo", "V2250", "vivo"),
    ("google", "Pixel 7", "google"),
)

SCREEN_PROFILES: tuple[tuple[int, int, int], ...] = (
    (720, 1280, 320),
    (720, 1520, 300),
    (720, 1600, 320),
    (900, 1600, 320),
    (1080, 1920, 420),
    (1080, 2280, 440),
    (1080, 2340, 440),
)
DEFAULT_CPU_CORES = 4
DEFAULT_RAM_GB = 4
VIETNAM_MOBILE_PREFIXES = ("032", "033", "034", "056", "058", "070", "076", "081", "083", "085")
GPU_MODEL_CHOICES: tuple[str, ...] = (
    "Adreno (TM) 530",
    "Adreno (TM) 610",
    "Adreno (TM) 619",
    "Adreno (TM) 640",
    "Adreno (TM) 650",
    "Adreno (TM) 660",
    "Adreno (TM) 730",
    "Adreno (TM) 740",
    "Mali-G68 MC4",
    "Mali-G78 MP14",
)


class MuMuEngineError(RuntimeError):
    """User-facing error raised when MuMuPlayer 12 or ADB fails."""


@dataclass(frozen=True)
class MuMuVMInfo:
    index: str
    name: str
    android_version: str
    is_started: bool
    adb_host: str = "127.0.0.1"
    adb_port: int | None = None

    @property
    def display_label(self) -> str:
        st = "Đang chạy" if self.is_started else "Đã tắt"
        return f"#{self.index} — {self.name} ({st})"


def generate_random_imei(rng: random.Random | None = None) -> str:
    r = rng or random
    tac = r.choice(("35693803", "35284511", "86489105", "35912309", "86741204"))
    body = tac + "".join(str(r.randint(0, 9)) for _ in range(6))
    digits = [int(ch) for ch in body]
    total = 0
    for idx, d in enumerate(digits):
        if idx % 2 == 1:
            doubled = d * 2
            total += doubled - 9 if doubled > 9 else doubled
        else:
            total += d
    check = (10 - (total % 10)) % 10
    return body + str(check)


def random_device_spec(rng: random.Random | None = None) -> dict[str, str]:
    r = rng or random
    brand, model, miit = r.choice(DEVICE_PROFILES)
    mac_bytes = [0x02] + [r.randint(0x00, 0xFF) for _ in range(5)]
    return {
        "brand": brand,
        "model": model,
        "miit": miit,
        "imei": generate_random_imei(r),
        "phone_number": f"{r.choice(VIETNAM_MOBILE_PREFIXES)}{r.randrange(10_000_000):07d}",
        "android_id": "".join(r.choice("0123456789abcdef") for _ in range(16)),
        "mac_address": ":".join(f"{b:02x}" for b in mac_bytes),
    }


def random_hardware_profile(rng: random.Random | None = None) -> dict[str, str]:
    r = rng or random
    width, height, dpi = r.choice(SCREEN_PROFILES)
    gpu = r.choice(GPU_MODEL_CHOICES)
    return {
        "resolution_width": str(width),
        "resolution_height": str(height),
        "resolution_dpi": str(dpi),
        "cpu": str(DEFAULT_CPU_CORES),
        "ram_gb": f"{DEFAULT_RAM_GB}.000000",
        "ram_label": f"{DEFAULT_RAM_GB}GB",
        "gpu_model": gpu,
    }


def find_mumu_manager(override: Path | str | None = None) -> Path | None:
    candidates: list[Path] = []
    if override is not None and str(override).strip():
        candidates.append(Path(str(override).strip()))
    env_p = os.environ.get("MUMU_MANAGER_PATH", "").strip()
    if env_p:
        candidates.append(Path(env_p))
    candidates.extend(MUMU_MANAGER_CANDIDATES)
    for path in candidates:
        if path.is_file():
            return path
    return None


def find_mumu_adb(manager_path: Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if manager_path is not None:
        m_dir = Path(manager_path).parent
        candidates.extend(
            [
                m_dir / "adb.exe",
                m_dir.parent / "nx_main" / "adb.exe",
                m_dir.parent / "nx_device" / "12.0" / "shell" / "adb.exe",
            ]
        )
    candidates.extend(
        [
            Path(r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"),
            Path(r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\adb.exe"),
            Path(r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\adb.exe"),
            Path(r"D:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"),
            Path(r"D:\Program Files\Netease\MuMuPlayerGlobal-12.0\shell\adb.exe"),
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def _parse_json_output(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if not text:
        return {}
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            loaded = json.loads(text[start : end + 1])
            if isinstance(loaded, dict):
                return loaded
        except ValueError:
            pass
    return {}


def _normalize_android_media_path(remote_path: str) -> str:
    """Chuẩn hóa đường dẫn /sdcard sang /storage/emulated/0 để MediaProvider Android 12+ nhận đúng."""
    cleaned = str(remote_path or "").strip()
    if not cleaned:
        return "/storage/emulated/0/DCIM/Autopost"
    cleaned = cleaned.rstrip("/") or "/"
    if cleaned == "/sdcard":
        return "/storage/emulated/0"
    if cleaned.startswith("/sdcard/"):
        return "/storage/emulated/0/" + cleaned[len("/sdcard/"):]
    return cleaned


class MuMuController:
    """Wrapper for MuMuManager.exe and ADB.exe to manage MuMuPlayer 12 VMs."""

    def __init__(self, manager_path: Path | str | None = None, adb_path: Path | str | None = None):
        self.manager_path = find_mumu_manager(manager_path)
        if self.manager_path is None:
            raise MuMuEngineError(
                "Không tìm thấy MuMuManager.exe trên máy. Hãy cài MuMuPlayer 12 trước khi chạy."
            )
        self.adb_path = Path(adb_path) if adb_path else find_mumu_adb(self.manager_path)
        if self.adb_path is None or not self.adb_path.is_file():
            raise MuMuEngineError("Không tìm thấy adb.exe đi kèm MuMuPlayer 12.")

    def _run_proc(self, cmd: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )

    def _mumu(self, *args: str, timeout: int = 120) -> dict[str, Any]:
        assert self.manager_path is not None
        res = self._run_proc([str(self.manager_path), *args], timeout=timeout)
        parsed = _parse_json_output(res.stdout)
        if not parsed and res.stderr:
            parsed = _parse_json_output(res.stderr)
        return parsed

    def _adb(self, serial: str | None, *args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
        assert self.adb_path is not None
        cmd = [str(self.adb_path)]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)
        return self._run_proc(cmd, timeout=timeout)

    def _adb_bytes(self, serial: str | None, *args: str, timeout: int = 30) -> bytes:
        assert self.adb_path is not None
        cmd = [str(self.adb_path)]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        res = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=creationflags)
        return res.stdout or b""

    def list_vms(self) -> list[MuMuVMInfo]:
        data = self._mumu("info", "-v", "all", timeout=40)
        vms: list[MuMuVMInfo] = []
        if "index" in data and isinstance(data.get("index"), (int, str)):
            items = [(str(data["index"]), data)]
        else:
            items = [(str(k), v) for k, v in data.items() if str(k).isdigit() and isinstance(v, dict)]
        for idx, info in sorted(items, key=lambda kv: int(kv[0])):
            adb_port_raw = info.get("adb_port")
            try:
                adb_port = int(adb_port_raw) if adb_port_raw else None
            except (TypeError, ValueError):
                adb_port = None
            vms.append(
                MuMuVMInfo(
                    index=idx,
                    name=str(info.get("name") or f"MuMu #{idx}"),
                    android_version=str(info.get("android_version") or "12"),
                    is_started=bool(info.get("is_android_started") or info.get("is_process_started")),
                    adb_host=str(info.get("adb_host_ip") or "127.0.0.1"),
                    adb_port=adb_port,
                )
            )
        return vms

    def get_vm_info(self, vm_index: str) -> MuMuVMInfo | None:
        idx = str(vm_index).strip()
        data = self._mumu("info", "-v", idx, timeout=30)
        info = data.get(idx) if isinstance(data.get(idx), dict) else data
        if not isinstance(info, dict) or not info:
            return None
        if info.get("errcode", 0) != 0 and "name" not in info:
            return None
        adb_port_raw = info.get("adb_port")
        try:
            adb_port = int(adb_port_raw) if adb_port_raw else None
        except (TypeError, ValueError):
            adb_port = None
        return MuMuVMInfo(
            index=idx,
            name=str(info.get("name") or f"MuMu #{idx}"),
            android_version=str(info.get("android_version") or "12"),
            is_started=bool(info.get("is_android_started") or info.get("is_process_started")),
            adb_host=str(info.get("adb_host_ip") or "127.0.0.1"),
            adb_port=adb_port,
        )

    def apply_hardware_fingerprint(
        self,
        vm_index: str,
        *,
        on_progress: Callable[[str], None] | None = None,
    ) -> dict[str, str]:
        hw = random_hardware_profile()
        if on_progress:
            on_progress(
                f"Đang random phần cứng MuMu #{vm_index}: "
                f"{hw['resolution_width']}x{hw['resolution_height']}@{hw['resolution_dpi']}dpi, "
                f"{hw['cpu']}C/{hw['ram_label']}, {hw['gpu_model']}..."
            )
        try:
            self._mumu(
                "setting", "-v", vm_index,
                "-k", "resolution_mode", "-val", "custom",
                "-k", "resolution_width.custom", "-val", hw["resolution_width"],
                "-k", "resolution_height.custom", "-val", hw["resolution_height"],
                "-k", "resolution_dpi.custom", "-val", hw["resolution_dpi"],
                "-k", "window_auto_rotate", "-val", "true",
                "-k", "performance_mode", "-val", "custom",
                "-k", "performance_cpu.custom", "-val", hw["cpu"],
                "-k", "performance_mem.custom", "-val", hw["ram_gb"],
                "-k", "gpu_mode", "-val", "custom",
                "-k", "gpu_model.custom", "-val", hw["gpu_model"],
                timeout=60,
            )
        except Exception:
            pass

        performance = self._mumu(
            "setting", "-v", vm_index,
            "-k", "performance_mode",
            "-k", "performance_cpu.custom",
            "-k", "performance_mem.custom",
            timeout=20,
        )
        try:
            cpu = int(performance.get("performance_cpu.custom", 0))
            ram_gb = float(performance.get("performance_mem.custom", 0))
        except (TypeError, ValueError):
            cpu, ram_gb = 0, 0.0
        if (
            performance.get("performance_mode") != "custom"
            or cpu != int(hw["cpu"])
            or ram_gb != float(hw["ram_gb"])
        ):
            raise MuMuEngineError(
                f"MuMu #{vm_index} không xác nhận được cấu hình {hw['cpu']} lõi / {hw['ram_label']} RAM."
            )
        return hw

    def clone_template_vm(
        self,
        template_index: str,
        *,
        randomize_device: bool = True,
        on_progress: Callable[[str], None] | None = None,
    ) -> tuple[str, dict[str, str]]:
        tpl_idx = str(template_index).strip()
        if not tpl_idx:
            raise MuMuEngineError("Chưa chọn máy ảo mẫu (Template VM) trong MuMuPlayer.")

        tpl_vm = self.get_vm_info(tpl_idx)
        if tpl_vm is None:
            raise MuMuEngineError(f"Không tìm thấy máy ảo mẫu (Template VM) #{tpl_idx} trong MuMuPlayer.")

        if on_progress:
            on_progress(f"Đang clone máy ảo sạch từ Template #{tpl_idx} ({tpl_vm.name})...")
        before_indices = {vm.index for vm in self.list_vms()}
        cloned = self._mumu("clone", "-v", tpl_idx, "-n", "1", timeout=150)

        vm_index: str | None = None
        for key, val in cloned.items():
            if key.isdigit() and key != tpl_idx and isinstance(val, dict) and val.get("errcode", 0) == 0:
                vm_index = key
                break
        if vm_index is None:
            after_vms = self.list_vms()
            new_indices = [vm.index for vm in after_vms if vm.index not in before_indices and vm.index != tpl_idx]
            if new_indices:
                vm_index = new_indices[-1]
        if vm_index is None or vm_index == tpl_idx:
            raise MuMuEngineError(f"Không clone được máy ảo mới từ Template #{tpl_idx}: {cloned}")

        spec = random_device_spec()
        if randomize_device:
            if on_progress:
                on_progress(
                    f"Đã clone MuMu #{vm_index}. Random thiết bị: {spec['brand']} {spec['model']} (IMEI ...{spec['imei'][-6:]})"
                )
            try:
                self._mumu(
                    "setting", "-v", vm_index,
                    "-k", "phone_brand", "-val", spec["brand"],
                    "-k", "phone_model", "-val", spec["model"],
                    "-k", "phone_miit", "-val", spec["miit"],
                    "-k", "phone_imei", "-val", spec["imei"],
                    "-k", "phone_number", "-val", spec["phone_number"],
                    timeout=60,
                )
            except Exception:
                pass
            for sim_k, sim_v in (
                ("android_id", spec["android_id"]),
                ("mac_address", spec["mac_address"]),
                ("imei", spec["imei"]),
            ):
                try:
                    self._mumu("simulation", "-v", vm_index, "-sk", sim_k, "-sv", sim_v, timeout=30)
                except Exception:
                    pass
            try:
                phone_settings = self._mumu(
                    "setting", "-v", vm_index, "-k", "phone_imei", "-k", "phone_number", timeout=20,
                )
                if (
                    str(phone_settings.get("phone_imei", "")) != spec["imei"]
                    or str(phone_settings.get("phone_number", "")) != spec["phone_number"]
                ):
                    raise MuMuEngineError(f"MuMu #{vm_index} không xác nhận được IMEI và số điện thoại mô phỏng.")
                hw = self.apply_hardware_fingerprint(vm_index, on_progress=on_progress)
            except Exception:
                self.shutdown_and_delete_vm(vm_index, on_progress=on_progress)
                raise
            spec.update(hw)

        return vm_index, spec

    def ensure_vm_running(
        self,
        vm_index: str,
        *,
        timeout: int = 120,
        on_progress: Callable[[str], None] | None = None,
    ) -> tuple[str, str]:
        idx = str(vm_index).strip()
        if on_progress:
            on_progress(f"Đang khởi động máy ảo MuMuPlayer #{idx}...")
        res = self._mumu("control", "-v", idx, "launch", timeout=60)
        if res.get("errcode", 0) not in (0, None):
            raise MuMuEngineError(f"Không mở được MuMuPlayer #{idx}: {res.get('errmsg', res)}")

        deadline = time.monotonic() + timeout
        serial = ""
        vm_name = f"MuMu #{idx}"
        while time.monotonic() < deadline:
            info = self._mumu("info", "-v", idx, timeout=30)
            raw = info.get(idx) if isinstance(info.get(idx), dict) else info
            if isinstance(raw, dict):
                vm_name = str(raw.get("name") or vm_name)
                if raw.get("is_android_started") and raw.get("adb_port"):
                    host = str(raw.get("adb_host_ip") or "127.0.0.1")
                    port = int(raw["adb_port"])
                    serial = f"{host}:{port}"
                    break
            time.sleep(2.0)

        if not serial:
            raise MuMuEngineError(f"MuMuPlayer #{idx} khởi động quá thời gian ({timeout}s).")

        self._adb(None, "connect", serial, timeout=20)
        while time.monotonic() < deadline:
            chk = self._adb(serial, "shell", "getprop", "sys.boot_completed", timeout=15)
            if chk.returncode == 0 and chk.stdout.strip() == "1":
                break
            time.sleep(1.5)
        time.sleep(2.0)

        try:
            self._mumu("control", "-v", idx, "show_window", timeout=20)
        except Exception:
            pass
        try:
            self._adb(serial, "shell", "setprop", "persist.sys.timezone", "Asia/Ho_Chi_Minh", timeout=15)
        except Exception:
            pass

        if on_progress:
            on_progress(f"MuMuPlayer #{idx} ({vm_name}) đã sẵn sàng (ADB {serial}).")
        return serial, vm_name

    def shutdown_vm(self, vm_index: str, *, timeout: int = 35, on_progress=None) -> None:
        idx = str(vm_index).strip()
        if on_progress:
            on_progress(f"Đang tắt máy ảo MuMuPlayer #{idx}...")
        try:
            self._mumu("control", "-v", idx, "shutdown", timeout=60)
        except Exception:
            pass

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                info = self._mumu("info", "-v", idx, timeout=20)
                raw = info.get(idx) if isinstance(info.get(idx), dict) else info
                if not raw or not raw.get("is_process_started", False):
                    break
            except Exception:
                break
            time.sleep(1.5)

    def shutdown_and_delete_vm(self, vm_index: str, *, on_progress=None) -> None:
        idx = str(vm_index).strip()
        self.shutdown_vm(idx, on_progress=on_progress)
        try:
            res = self._mumu("delete", "-v", idx, timeout=60)
            if res.get("errcode", 0) != 0:
                time.sleep(3.0)
                self._mumu("delete", "-v", idx, timeout=60)
        except Exception:
            pass
        if on_progress:
            on_progress(f"Đã tắt và xóa máy ảo tạm MuMu #{idx}.")

    def clear_android_http_proxy(self, serial: str) -> None:
        """Clear any stale Android global http_proxy setting."""
        try:
            self._adb(serial, "shell", "settings", "put", "global", "http_proxy", ":0", timeout=15)
        except Exception:
            pass

    def detach_local_relay_proxy(self, serial: str, *, relay_port: int | None = None) -> None:
        """Remove Android global http_proxy and clean up adb reverse tunnel."""
        self.clear_android_http_proxy(serial)
        try:
            if relay_port is not None:
                self._adb(serial, "reverse", "--remove", f"tcp:{int(relay_port)}", timeout=15)
            else:
                self._adb(serial, "reverse", "--remove-all", timeout=15)
        except Exception:
            pass

    def check_vm_exit_ip(
        self,
        serial: str,
        *,
        proxy_url: str = "",
        attempts: int = 3,
        on_progress: Callable[[str], None] | None = None,
    ) -> str:
        endpoints = ("https://api.ipify.org", "https://ipv4.icanhazip.com")
        for attempt in range(attempts):
            for url in endpoints:
                try:
                    cmd = ["shell", "curl", "-s", "--max-time", "12"]
                    if proxy_url.strip():
                        cmd.extend(["-x", proxy_url.strip()])
                    cmd.append(url)
                    res = self._adb(serial, *cmd, timeout=20)
                    raw_ip = (res.stdout or "").strip().splitlines()[0].strip() if res.stdout else ""
                    if raw_ip and re.fullmatch(r"[0-9a-fA-F:.]{7,45}", raw_ip):
                        if on_progress:
                            on_progress(f"IP thoát thực tế trong MuMuPlayer: {raw_ip}")
                        return raw_ip
                except Exception:
                    continue
            if attempt + 1 < attempts:
                time.sleep(2.0)
        return ""

    def attach_local_relay_proxy(
        self,
        serial: str,
        relay_port: int,
        proxy: ProxyConfig,
        *,
        verify_ip: bool = True,
        relay: LocalProxyRelay | None = None,
        on_progress: Callable[[str], None] | None = None,
    ) -> str:
        """Route MuMuPlayer VM traffic through host LocalProxyRelay via adb reverse + global http_proxy."""
        port = int(relay_port)
        rev = self._adb(serial, "reverse", f"tcp:{port}", f"tcp:{port}", timeout=20)
        if rev.returncode != 0:
            raise MuMuEngineError(
                f"Không chuyển tiếp được Local Proxy Relay (adb reverse tcp:{port}): {(rev.stderr or rev.stdout).strip()}"
            )

        target = f"127.0.0.1:{port}"
        res = self._adb(serial, "shell", "settings", "put", "global", "http_proxy", target, timeout=15)
        if res.returncode != 0:
            raise MuMuEngineError(
                f"Không gắn được global http_proxy={target} vào máy ảo: {(res.stderr or res.stdout).strip()}"
            )

        try:
            self._adb(serial, "shell", "setprop", "persist.sys.timezone", "Asia/Ho_Chi_Minh", timeout=15)
        except Exception:
            pass

        exit_ip = ""
        if verify_ip:
            before_conns = relay.connection_count if relay is not None else None
            exit_ip = self.check_vm_exit_ip(
                serial,
                proxy_url=f"http://{target}",
                attempts=3,
                on_progress=on_progress,
            )
            if not exit_ip:
                raise MuMuEngineError(
                    f"Proxy {proxy.display_label} không phản hồi khi kiểm tra IP thoát từ máy ảo (dừng để tránh lộ IP thật)."
                )
            if before_conns is not None and relay is not None and relay.connection_count <= before_conns:
                raise MuMuEngineError(
                    f"Lưu lượng kiểm tra IP trong MuMuPlayer không đi qua Local Proxy Relay "
                    f"(IP nhận được: {exit_ip}) — dừng để tránh lộ IP thật."
                )

        if on_progress:
            ip_note = f" | IP thoát xác nhận: {exit_ip}" if exit_ip else ""
            on_progress(f"Đã gắn proxy {proxy.display_label} qua Local Relay ({target}){ip_note}.")
        return exit_ip

    def list_third_party_packages(self, serial: str) -> set[str]:
        res = self._adb(serial, "shell", "pm", "list", "packages", "-3", timeout=20)
        pkgs: set[str] = set()
        for line in (res.stdout or "").splitlines():
            line = line.strip()
            if line.startswith("package:"):
                pkg = line.split("package:", 1)[1].strip()
                if pkg:
                    pkgs.add(pkg)
        return pkgs

    def is_package_installed(self, serial: str, package_name: str) -> bool:
        if not package_name:
            return False
        res = self._adb(serial, "shell", "pm", "list", "packages", package_name, timeout=20)
        return any(
            ln.strip() == f"package:{package_name}"
            for ln in (res.stdout or "").splitlines()
        )

    def disable_play_store_updates(self, serial: str) -> bool:
        """Disable Play Store for Android user 0 on a temporary VM."""
        package = "com.android.vending"
        list_enabled = ("shell", "pm", "list", "packages", "-e", "--user", "0", package)
        result = self._adb(serial, *list_enabled, timeout=20)
        if result.returncode != 0:
            raise MuMuEngineError("Không kiểm tra được trạng thái CH Play trên máy ảo.")
        if f"package:{package}" not in result.stdout.split():
            return False

        result = self._adb(serial, "shell", "pm", "disable-user", "--user", "0", package, timeout=20)
        if result.returncode != 0:
            details = (result.stderr or result.stdout).strip()
            raise MuMuEngineError(f"Không tắt được CH Play trên máy ảo: {details}")

        result = self._adb(serial, *list_enabled, timeout=20)
        if result.returncode != 0 or f"package:{package}" in result.stdout.split():
            raise MuMuEngineError("Không xác nhận được CH Play đã tắt trên máy ảo.")
        return True

    def install_apk_or_xapk(
        self,
        serial: str,
        pkg_path: Path,
        cache_root: Path,
        *,
        default_package: str = TIKTOK_STUDIO_PACKAGE,
        on_progress: Callable[[str], None] | None = None,
    ) -> str:
        pkg_path = Path(pkg_path)
        if not pkg_path.is_file():
            raise MuMuEngineError(f"Không tìm thấy file cài đặt APK/XAPK: {pkg_path}")

        before_pkgs = self.list_third_party_packages(serial)
        ext = pkg_path.suffix.lower()

        if ext == ".apk":
            if on_progress:
                on_progress(f"Đang truyền & cài đặt {pkg_path.name} vào MuMuPlayer...")
            res = self._adb(serial, "install", "-r", "-g", str(pkg_path), timeout=240)
            output = (res.stdout or "") + "\n" + (res.stderr or "")
            if res.returncode != 0 or "Success" not in output:
                raise MuMuEngineError(f"Cài {pkg_path.name} thất bại: {output.strip()[:260]}")
        else:
            extract_dir = Path(cache_root) / "xapk_cache" / pkg_path.stem
            extract_dir.mkdir(parents=True, exist_ok=True)
            manifest_pkg = ""
            apk_files: list[Path] = []
            if on_progress:
                on_progress(f"Đang giải nén & cài đặt {pkg_path.name} vào MuMuPlayer...")
            with zipfile.ZipFile(pkg_path, "r") as zf:
                names = zf.namelist()
                if "manifest.json" in names:
                    try:
                        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                        manifest_pkg = str(manifest.get("package_name") or "").strip()
                    except Exception:
                        pass
                for name in names:
                    if not name.endswith(".apk"):
                        continue
                    if name.endswith(".xxhdpi.apk") or name.endswith(_SKIP_LANG_SUFFIXES):
                        continue
                    target = extract_dir / Path(name).name
                    if not target.is_file():
                        with zf.open(name) as src, open(target, "wb") as dst:
                            dst.write(src.read())
                    apk_files.append(target)

            if not apk_files:
                raise MuMuEngineError(f"Không tìm thấy file .apk hợp lệ trong {pkg_path.name}.")

            res = self._adb(
                serial,
                "install-multiple",
                "-r",
                "-g",
                *(str(p) for p in apk_files),
                timeout=300,
            )
            output = (res.stdout or "") + "\n" + (res.stderr or "")
            if res.returncode != 0 or "Success" not in output:
                raise MuMuEngineError(f"Cài {pkg_path.name} thất bại: {output.strip()[:260]}")
            if manifest_pkg:
                default_package = manifest_pkg

        after_pkgs = self.list_third_party_packages(serial)
        new_pkgs = after_pkgs - before_pkgs
        detected_pkg = default_package
        if default_package not in after_pkgs:
            if new_pkgs:
                detected_pkg = sorted(new_pkgs)[0]
        if on_progress:
            on_progress(f"Đã cài xong gói {detected_pkg} vào MuMuPlayer.")
        return detected_pkg

    def launch_app(self, serial: str, package_name: str) -> None:
        self._adb(
            serial,
            "shell",
            "monkey",
            "-p",
            package_name,
            "-c",
            "android.intent.category.LAUNCHER",
            "1",
            timeout=30,
        )

    def force_stop_app(self, serial: str, package_name: str) -> None:
        if not package_name:
            return
        try:
            self._adb(serial, "shell", "am", "force-stop", package_name, timeout=15)
        except Exception:
            pass

    def scan_media_file(self, serial: str, remote_path: str) -> bool:
        """Kích hoạt MediaProvider (Android 12+) quét và index file media mới đẩy vào MediaStore."""
        canonical_path = _normalize_android_media_path(remote_path)
        filename = Path(canonical_path).name
        suffix = Path(canonical_path).suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
            media_uri = "content://media/external/images/media"
        elif suffix in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
            media_uri = "content://media/external/video/media"
        else:
            media_uri = "content://media/external/file"

        scan_res = self._adb(
            serial,
            "shell",
            "content",
            "call",
            "--uri",
            "content://media",
            "--method",
            "scan_file",
            "--arg",
            canonical_path,
            timeout=25,
        )
        self._adb(
            serial,
            "shell",
            "am",
            "broadcast",
            "-a",
            "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
            "-d",
            f"file://{canonical_path}",
            timeout=20,
        )

        if scan_res.returncode == 0 and "content://media/" in (scan_res.stdout or ""):
            return True

        q_res = self._adb(
            serial,
            "shell",
            "content",
            "query",
            "--uri",
            media_uri,
            "--projection",
            "_id:_display_name",
            "--where",
            f"_display_name='{filename}'",
            timeout=20,
        )
        if "Row:" in (q_res.stdout or ""):
            return True

        self._adb(
            serial,
            "shell",
            "content",
            "call",
            "--uri",
            "content://media",
            "--method",
            "scan_volume",
            "--arg",
            "external_primary",
            timeout=30,
        )
        time.sleep(0.8)
        q_res2 = self._adb(
            serial,
            "shell",
            "content",
            "query",
            "--uri",
            media_uri,
            "--projection",
            "_id:_display_name",
            "--where",
            f"_display_name='{filename}'",
            timeout=20,
        )
        return "Row:" in (q_res2.stdout or "")

    def clear_pushed_media(self, serial: str, remote_dir: str = "/storage/emulated/0/DCIM/Autopost") -> None:
        canonical_dir = _normalize_android_media_path(remote_dir)
        self._adb(serial, "shell", "rm", "-rf", canonical_dir, timeout=20)
        self._adb(serial, "shell", "mkdir", "-p", canonical_dir, timeout=15)
        try:
            self._adb(
                serial,
                "shell",
                "content",
                "call",
                "--uri",
                "content://media",
                "--method",
                "scan_volume",
                "--arg",
                "external_primary",
                timeout=25,
            )
        except Exception:
            pass

    def push_media_to_vm(
        self,
        serial: str,
        local_file: Path,
        *,
        remote_dir: str = "/storage/emulated/0/DCIM/Autopost",
        clear_first: bool = True,
    ) -> str:
        src = Path(local_file)
        if not src.is_file():
            raise MuMuEngineError(f"Không tìm thấy tệp media để đẩy vào MuMuPlayer: {src}")
        canonical_dir = _normalize_android_media_path(remote_dir)
        if clear_first:
            self.clear_pushed_media(serial, remote_dir=canonical_dir)
        else:
            self._adb(serial, "shell", "mkdir", "-p", canonical_dir, timeout=15)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        remote_path = f"{canonical_dir.rstrip('/')}/ap_{stamp}{src.suffix.lower()}"
        push_res = self._adb(serial, "push", str(src), remote_path, timeout=180)
        if push_res.returncode != 0:
            raise MuMuEngineError(
                f"Không đẩy được file {src.name} vào MuMuPlayer: {(push_res.stderr or push_res.stdout).strip()}"
            )

        exists_res = self._adb(serial, "shell", "test", "-s", remote_path, timeout=15)
        if exists_res.returncode != 0:
            raise MuMuEngineError(
                f"File {src.name} đã đẩy nhưng không tồn tại hoặc rỗng trong MuMuPlayer ({remote_path})."
            )

        try:
            self._adb(serial, "shell", "chmod", "664", remote_path, timeout=10)
        except Exception:
            pass

        self.scan_media_file(serial, remote_path)
        return remote_path

    def capture_screenshot(self, serial: str, out_path: Path) -> Path | None:
        try:
            png_bytes = self._adb_bytes(serial, "exec-out", "screencap", "-p", timeout=20)
            if png_bytes.startswith(b"\x89PNG"):
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(png_bytes)
                return out_path
        except Exception:
            pass
        return None

    def dump_ui_xml(self, serial: str) -> str:
        remote_xml = "/sdcard/_ap_ui.xml"
        self._adb(serial, "shell", "uiautomator", "dump", remote_xml, timeout=25)
        cat_res = self._adb(serial, "shell", "cat", remote_xml, timeout=20)
        try:
            self._adb(serial, "shell", "rm", "-f", remote_xml, timeout=10)
        except Exception:
            pass
        return (cat_res.stdout or "").strip()


def parse_bounds(bounds: str) -> tuple[int, int, int, int] | None:
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds or "")
    if not m:
        return None
    return tuple(int(v) for v in m.groups())  # type: ignore[return-value]


def parse_ui_nodes(xml_text: str) -> list[dict[str, str]]:
    cleaned = (xml_text or "").strip()
    if not cleaned.startswith("<"):
        return []
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError:
        return []
    nodes: list[dict[str, str]] = []
    for node in root.iter("node"):
        nodes.append(
            {
                "text": (node.attrib.get("text") or "").strip(),
                "desc": (node.attrib.get("content-desc") or "").strip(),
                "id": (node.attrib.get("resource-id") or "").strip(),
                "cls": (node.attrib.get("class") or "").strip(),
                "bounds": (node.attrib.get("bounds") or "").strip(),
                "clickable": node.attrib.get("clickable", "false"),
                "enabled": node.attrib.get("enabled", "true"),
                "checked": node.attrib.get("checked", "false"),
                "password": node.attrib.get("password", "false"),
            }
        )
    return nodes


def all_nodes_text(nodes: list[dict[str, str]]) -> str:
    parts: list[str] = []
    for n in nodes:
        if n.get("text"):
            parts.append(n["text"])
        if n.get("desc"):
            parts.append(n["desc"])
    return "\n".join(parts)


def find_node(
    nodes: list[dict[str, str]],
    pattern: re.Pattern[str],
    *,
    cls_contains: str = "",
    clickable_only: bool = False,
    enabled_only: bool = True,
    prefer_topmost: bool = False,
) -> dict[str, str] | None:
    iter_nodes = reversed(nodes) if prefer_topmost else nodes
    for n in iter_nodes:
        if enabled_only and n.get("enabled") == "false":
            continue
        if clickable_only and n.get("clickable") != "true":
            continue
        if cls_contains and cls_contains not in n.get("cls", ""):
            continue
        if pattern.search(n.get("text", "")) or pattern.search(n.get("desc", "")):
            return n
    return None


def find_all_nodes(
    nodes: list[dict[str, str]],
    pattern: re.Pattern[str],
    *,
    cls_contains: str = "",
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for n in nodes:
        if cls_contains and cls_contains not in n.get("cls", ""):
            continue
        if pattern.search(n.get("text", "")) or pattern.search(n.get("desc", "")):
            out.append(n)
    return out


_COUNT_VALUE_RE = re.compile(
    r"^\s*(\d[\d\s.,]*(?:\s*(?:tỷ|ty|triệu|nghìn|ngàn|tr|k|m|b|n|t))?)\s*$",
    re.IGNORECASE,
)


def extract_android_profile_stats(nodes: list[dict[str, str]]) -> dict[str, str]:
    """Extract @username, followers_raw, and likes_raw from Android TikTok / TikTok Studio XML nodes."""
    username = ""
    followers_raw = ""
    likes_raw = ""

    ordered_texts: list[str] = []
    for n in nodes:
        for val in (n.get("text", ""), n.get("desc", "")):
            v = val.strip()
            if not v:
                continue
            ordered_texts.append(v)
            if not username:
                m_user = re.search(r"@[A-Za-z0-9._]{2,}", v)
                if m_user:
                    username = m_user.group(0)

    joined = "\n".join(ordered_texts)

    # 1. Inline label+number patterns (e.g. "1.2K Followers", "120 Người theo dõi", "Likes 350")
    m_f_inline = re.search(
        r"(\d[\d\s.,]*(?:\s*(?:tỷ|ty|triệu|nghìn|ngàn|tr|k|m|b|n|t))?)\s*(?:followers?|người\s*theo\s*dõi)",
        joined,
        re.I,
    )
    if m_f_inline:
        followers_raw = m_f_inline.group(1).strip()

    m_l_inline = re.search(
        r"(\d[\d\s.,]*(?:\s*(?:tỷ|ty|triệu|nghìn|ngàn|tr|k|m|b|n|t))?)\s*(?:likes?|lượt\s*thích|thích)",
        joined,
        re.I,
    )
    if m_l_inline:
        likes_raw = m_l_inline.group(1).strip()

    # 2. Stacked Android TextView pairs: number node right before/after label node
    for idx, txt in enumerate(ordered_texts):
        low = txt.lower()
        if not followers_raw and re.fullmatch(r"(?:followers?|người\s*theo\s*dõi)", low):
            if idx > 0 and _COUNT_VALUE_RE.fullmatch(ordered_texts[idx - 1]):
                followers_raw = ordered_texts[idx - 1].strip()
            elif idx + 1 < len(ordered_texts) and _COUNT_VALUE_RE.fullmatch(ordered_texts[idx + 1]):
                followers_raw = ordered_texts[idx + 1].strip()
        if not likes_raw and re.fullmatch(r"(?:likes?|lượt\s*thích|thích)", low):
            if idx > 0 and _COUNT_VALUE_RE.fullmatch(ordered_texts[idx - 1]):
                likes_raw = ordered_texts[idx - 1].strip()
            elif idx + 1 < len(ordered_texts) and _COUNT_VALUE_RE.fullmatch(ordered_texts[idx + 1]):
                likes_raw = ordered_texts[idx + 1].strip()

    return {
        "username": username,
        "followers_raw": followers_raw,
        "likes_raw": likes_raw,
    }


@dataclass
class MuMuDeviceSession:
    """Active MuMuPlayer 12 VM + ADB + uiautomator2 session for one TikTok account."""

    controller: MuMuController
    vm_index: str
    vm_name: str
    serial: str
    template_index: str = "0"
    delete_vm_after: bool = True
    device_spec: dict[str, str] = field(default_factory=dict)
    device: Any = None
    studio_package: str = ""
    tiktok_package: str = ""
    active_package: str = ""
    exit_ip: str = ""
    proxy_relay: LocalProxyRelay | None = None
    _closed: bool = False

    def connect_u2(self) -> Any:
        if self.device is not None:
            return self.device
        try:
            import uiautomator2 as u2

            self.device = u2.connect(self.serial)
        except Exception:
            self.device = None
        return self.device

    def dump_xml(self) -> str:
        if self.device is not None:
            try:
                xml_str = self.device.dump_hierarchy()
                if xml_str and "<node" in xml_str:
                    return xml_str
            except Exception:
                pass
        return self.controller.dump_ui_xml(self.serial)

    def dump_nodes(self) -> list[dict[str, str]]:
        return parse_ui_nodes(self.dump_xml())

    def foreground_package(self) -> str:
        result = self.controller._adb(self.serial, "shell", "dumpsys", "window", timeout=10)
        if result.returncode != 0:
            return ""
        focus = re.search(r"(?m)^\s*mCurrentFocus=[^\r\n]*?\s([\w.]+)/[^\s}]+", result.stdout)
        return focus.group(1) if focus else ""

    def app_pid(self, package: str) -> str:
        try:
            result = self.controller._adb(self.serial, "shell", "pidof", package, timeout=5)
            pid = result.stdout.strip()
            return pid if result.returncode == 0 and pid.isdecimal() else ""
        except (OSError, subprocess.TimeoutExpired, MuMuEngineError):
            return ""

    def app_pid_had_native_crash(self, package: str, pid: str) -> bool:
        if not pid or not package:
            return False
        try:
            result = self.controller._adb(self.serial, "shell", "dumpsys", "activity", "exit-info", package, timeout=8)
        except (OSError, subprocess.TimeoutExpired, MuMuEngineError):
            return False
        if result.returncode != 0:
            return False
        return any(
            re.search(rf"(?m)^\s*pid={re.escape(pid)}\s*$", entry)
            and re.search(rf"(?m)^\s*process={re.escape(package)}\s*$", entry)
            and re.search(r"(?m)^\s*reason=5\s*\(APP CRASH\(NATIVE\)\)", entry)
            for entry in result.stdout.split("ApplicationExitInfo #")[1:]
        )

    def tap(self, x: int, y: int) -> None:
        self.controller._adb(self.serial, "shell", "input", "tap", str(int(x)), str(int(y)), timeout=15)

    def tap_node(self, node: dict[str, str], *, bias_x: float = 0.5, bias_y: float = 0.5) -> bool:
        rect = parse_bounds(node.get("bounds", ""))
        if rect is None:
            return False
        x1, y1, x2, y2 = rect
        cx = int(x1 + (x2 - x1) * bias_x)
        cy = int(y1 + (y2 - y1) * bias_y)
        self.tap(cx, cy)
        return True

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> None:
        self.controller._adb(
            self.serial,
            "shell",
            "input",
            "swipe",
            str(int(x1)),
            str(int(y1)),
            str(int(x2)),
            str(int(y2)),
            str(int(duration_ms)),
            timeout=20,
        )

    def keyevent(self, code: int) -> None:
        self.controller._adb(self.serial, "shell", "input", "keyevent", str(int(code)), timeout=15)

    def input_text(self, text: str, node: dict[str, str] | None = None, *, clear: bool = True) -> None:
        if node is not None:
            self.tap_node(node)
            time.sleep(0.5)
        u2_dev = self.connect_u2()
        if u2_dev is not None:
            try:
                u2_dev.send_keys(text, clear=clear)
                return
            except Exception:
                pass
            if clear:
                try:
                    u2_dev.clear_text()
                except Exception:
                    pass
            try:
                u2_dev.set_clipboard(text)
                time.sleep(0.25)
                self.keyevent(279)  # KEYCODE_PASTE
                return
            except Exception:
                pass
        if clear and node is not None and node.get("text"):
            self.keyevent(123)
            for _ in range(min(60, len(node["text"]) + 4)):
                self.keyevent(67)
        escaped = text.replace(" ", "%s").replace("'", "\\'")
        self.controller._adb(self.serial, "shell", "input", "text", escaped, timeout=20)

    def launch_package(self, package_name: str) -> None:
        self.controller.launch_app(self.serial, package_name)
        self.active_package = package_name

    def launch_studio_or_tiktok(self) -> str:
        target = self.studio_package or self.tiktok_package
        if not target:
            raise MuMuEngineError("Chưa có gói TikTok Studio hoặc TikTok nào được cài trên MuMuPlayer.")
        self.launch_package(target)
        return target

    def push_media(self, local_file: Path, *, clear_first: bool = True) -> str:
        return self.controller.push_media_to_vm(self.serial, local_file, clear_first=clear_first)

    def rescan_media(self, remote_path: str) -> bool:
        return self.controller.scan_media_file(self.serial, remote_path)

    def clear_media(self) -> None:
        self.controller.clear_pushed_media(self.serial)

    def screenshot(self, out_path: Path) -> Path | None:
        return self.controller.capture_screenshot(self.serial, out_path)

    def close(
        self,
        *,
        keep_open: bool = False,
        force_delete: bool = False,
        on_progress: Callable[[str], None] | None = None,
    ) -> None:
        if self._closed:
            return
        if keep_open and not force_delete:
            if on_progress:
                on_progress(f"Giữ máy ảo MuMuPlayer #{self.vm_index} mở theo tùy chọn của người dùng.")
            return

        self._closed = True
        tpl = str(self.template_index).strip()
        if (self.delete_vm_after or force_delete) and self.vm_index and self.vm_index != tpl:
            self.controller.shutdown_and_delete_vm(self.vm_index, on_progress=on_progress)
        elif self.vm_index:
            self.controller.shutdown_vm(self.vm_index, on_progress=on_progress)
