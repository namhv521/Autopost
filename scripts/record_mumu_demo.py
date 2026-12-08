"""Ghi tọa độ chuột và ảnh Android trong một cửa sổ MuMu được chọn."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from collections import deque
from io import BytesIO
import json
from pathlib import Path
from subprocess import TimeoutExpired
from threading import Event, Thread
import time

from PIL import Image, ImageDraw

from autopost.browser.mumu_engine import MuMuController


def _display_window(user32, window: int) -> int:
    matches = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(child, _):
        name = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(child, name, len(name))
        if name.value.casefold() == "nemuwin" and user32.IsWindowVisible(child):
            matches.append(child)
        return True

    user32.EnumChildWindows(window, visit, 0)
    if len(matches) != 1:
        raise RuntimeError("Không xác định được đúng một vùng hiển thị Android trong cửa sổ MuMu.")
    return matches[0]


def _cursor_fraction(user32, display: int) -> tuple[float, float] | None:
    pointer = wintypes.POINT()
    bounds = wintypes.RECT()
    if not user32.GetCursorPos(ctypes.byref(pointer)) or not user32.GetWindowRect(display, ctypes.byref(bounds)):
        return None
    if bounds.left <= pointer.x < bounds.right and bounds.top <= pointer.y < bounds.bottom:
        return (
            (pointer.x - bounds.left) / (bounds.right - bounds.left),
            (pointer.y - bounds.top) / (bounds.bottom - bounds.top),
        )
    return None


def _capture_frames(serial: str, frames: deque, stop: Event) -> None:
    controller = MuMuController()
    while not stop.is_set():
        try:
            png = controller._adb_bytes(serial, "exec-out", "screencap", "-p", timeout=5)
            if png.startswith(b"\x89PNG\r\n\x1a\n"):
                frames.append((time.monotonic(), png))
        except (OSError, TimeoutExpired):
            pass
        stop.wait(0.35)


def _save_click_frame(directory: Path, index: int, frame: bytes, xy: tuple[float, float]) -> tuple[int, int]:
    stem = f"{index:04d}"
    (directory / f"{stem}_before.png").write_bytes(frame)
    with Image.open(BytesIO(frame)) as source:
        image = source.convert("RGB")
        x, y = int(xy[0] * image.width), int(xy[1] * image.height)
        draw = ImageDraw.Draw(image)
        draw.ellipse((x - 15, y - 15, x + 15, y + 15), outline="#ff3434", width=3)
        image.save(directory / f"{stem}_target.png")
    return x, y


def record(serial: str, window: int, output: Path) -> None:
    user32 = ctypes.windll.user32
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    user32.GetForegroundWindow.restype = wintypes.HWND
    display = _display_window(user32, window)
    output.mkdir(parents=True, exist_ok=False)
    frames = deque(maxlen=6)
    stop = Event()
    worker = Thread(target=_capture_frames, args=(serial, frames, stop), daemon=True)
    worker.start()
    click_index = 0
    pending: list[tuple[int, float]] = []
    last_mouse = None
    last_sample = 0.0
    pressed = bool(user32.GetAsyncKeyState(1) & 0x8000)
    started = time.monotonic()

    try:
        with (output / "events.jsonl").open("w", encoding="utf-8", buffering=1) as events:
            ready = False
            while user32.IsWindow(window) and not (output / "stop.flag").exists():
                now = time.monotonic()
                available = frames.copy()
                if not ready and available:
                    ready = True
                    (output / "ready.flag").touch()
                    print(f"Bắt đầu ghi MuMu: {output}", flush=True)
                elif not ready and (now - started > 15 or not worker.is_alive()):
                    raise RuntimeError("Không lấy được ảnh Android để bắt đầu ghi.")
                down = bool(user32.GetAsyncKeyState(1) & 0x8000)
                point = _cursor_fraction(user32, display) if user32.GetForegroundWindow() == window else None
                if ready and point is not None:
                    elapsed = round(now - started, 3)
                    if down and not pressed:
                        click_index += 1
                        previous = next(((at, png) for at, png in reversed(available) if at <= now), None)
                        click = {"event": "click", "id": click_index, "seconds": elapsed, "relative_xy": point}
                        if previous is not None:
                            click["android_xy"] = _save_click_frame(output, click_index, previous[1], point)
                            click["before_age_seconds"] = round(now - previous[0], 3)
                        events.write(json.dumps(click) + "\n")
                        pending.append((click_index, now + 0.8))
                    elif point != last_mouse and now - last_sample >= 0.05:
                        events.write(json.dumps({
                            "event": "move", "seconds": elapsed, "relative_xy": point,
                        }) + "\n")
                        last_sample = now
                while pending and available and available[-1][0] >= pending[0][1]:
                    index, _ = pending.pop(0)
                    (output / f"{index:04d}_after.png").write_bytes(available[-1][1])
                pressed, last_mouse = down, point
                time.sleep(0.01)
    finally:
        stop.set()
        worker.join(timeout=6)
    print(f"Đã ghi {click_index} cú bấm.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--hwnd", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    record(args.serial, args.hwnd, args.output)


if __name__ == "__main__":
    main()
