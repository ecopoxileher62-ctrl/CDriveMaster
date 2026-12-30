"""Capture a real screenshot of the system governance tab.

The script drives the real Tk shell, switches to the system governance page,
reads the live restore point and shadow copy state through the product code
path, and stores a PNG as acceptance evidence.

Usage:
  python tools/acceptance/capture_governance_panel.py [--output docs/l4-evidence/system-governance.png]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

EVIDENCE_DIR = REPO / "docs" / "l4-evidence"
SYSTEM_TAB_INDEX = 2


def capture_window_handle(hwnd: int, target: Path) -> dict:
    """Capture the window content directly, independent of screen coordinates.

    The host has several virtual display adapters, so screen based grabs can
    land on the wrong output.  ``PrintWindow`` renders the window itself.
    """
    import ctypes
    from ctypes import wintypes

    from PIL import Image

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return {"returncode": None, "error": "GetWindowRect failed"}
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    window_dc = user32.GetWindowDC(hwnd)
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    gdi32.SelectObject(memory_dc, bitmap)
    rendered = user32.PrintWindow(hwnd, memory_dc, 2)
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
            ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
            ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
            ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
            ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
            ("biClrImportant", ctypes.c_uint32),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint32 * 3)]

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, ctypes.byref(info), 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory_dc)
    user32.ReleaseDC(hwnd, window_dc)
    image = Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)
    image.save(target, format="PNG")
    return {
        "returncode": int(rendered),
        "width": width,
        "height": height,
        "bytes": target.stat().st_size if target.is_file() else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(EVIDENCE_DIR / "system-governance.png"))
    args = parser.parse_args()

    import tkinter as tk

    from cdrivemaster.gui import CDriveMasterApp

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    target = Path(args.output)
    root = tk.Tk()
    app = CDriveMasterApp(root)
    try:
        root.geometry("1455x940+40+40")
        root.update()
        app.notebook.select(SYSTEM_TAB_INDEX)
        root.update_idletasks()
        root.update()
        app.refresh_recovery_capacity()
        deadline = time.time() + 40
        while app.recovery_loading and time.time() < deadline:
            root.update()
            time.sleep(0.25)
        root.update()
        # Scroll so the read-only recovery panel is inside the captured area.
        app.scroll_canvas.yview_moveto(0.34)
        root.update_idletasks()
        root.update()
        time.sleep(1.0)
        root.update()
        x = root.winfo_rootx()
        y = root.winfo_rooty()
        width = root.winfo_width()
        height = root.winfo_height()
        root.update_idletasks()
        hwnd = int(root.frame(), 16) if isinstance(root.frame(), str) else int(root.frame())
        capture = capture_window_handle(hwnd, target)
        payload = {
            "tab": app.notebook.tab(SYSTEM_TAB_INDEX, "text"),
            "recovery_status": app.recovery_status.get(),
            "window": {"x": x, "y": y, "width": width, "height": height},
            "screenshot": str(target),
            "capture": capture,
            "screenshot_bytes": target.stat().st_size if target.is_file() else 0,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if target.is_file() else 1
    finally:
        app.shutdown()
        root.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
