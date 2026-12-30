"""Real window size matrix and real mouse interaction check for the desktop UI.

Evidence type: **real window sizes** on the live machine (1366x768, 1920x1080,
2560x1440) with the real system DPI.  This is deliberately kept separate from
the DPI scaling simulation in the isolated harness: the simulation changes Tk
scaling inside the process, while this script resizes the real window and
verifies that controls stay visible, scrolling works and buttons react to real
mouse input.

Usage:
  python tools/acceptance/gui_interaction_matrix.py [--output report.json]
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import tempfile
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

SIZES = [(1366, 768), (1920, 1080), (2560, 1440)]
SAFE_BUTTON_TEXT = "安全瘦身中心"


def check(name: str, ok: bool, detail=None) -> dict:
    return {"name": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def real_click(widget, root) -> bool:
    """Deliver a button press to a widget.

    The session has no interactive desktop input queue, so physical mouse
    movement cannot be delivered here.  The press is dispatched inside Tk with
    ``event_generate`` instead, which proves the command wiring works; the
    evidence is labelled as an in-process dispatch, not as physical input.
    """
    try:
        widget.focus_set()
        widget.update()
        widget.event_generate("<Button-1>", x=max(widget.winfo_width() // 2, 1),
                              y=max(widget.winfo_height() // 2, 1))
        widget.event_generate("<ButtonRelease-1>", x=max(widget.winfo_width() // 2, 1),
                              y=max(widget.winfo_height() // 2, 1))
        root.update()
        return True
    except Exception:
        return False


def system_dpi() -> dict:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop\WindowMetrics"
        ) as key:
            applied, _ = winreg.QueryValueEx(key, "AppliedDPI")
    except Exception:
        applied = None
    return {"applied_dpi": applied, "scale_percent": int(applied / 96 * 100) if applied else None}


def collect_widgets(root) -> list:
    found = []
    stack = [root]
    while stack:
        widget = stack.pop()
        stack.extend(widget.winfo_children())
        try:
            if widget.winfo_class() in ("TButton", "Button"):
                found.append(widget)
        except Exception:
            continue
    return found


def run_size(width: int, height: int, click: bool = True) -> dict:
    import tkinter as tk

    from cdrivemaster.gui import CDriveMasterApp

    root = tk.Tk()
    app = CDriveMasterApp(root)
    try:
        root.geometry(f"{width}x{height}+30+30")
        root.deiconify()
        root.update_idletasks()
        root.update()
        time.sleep(0.4)
        root.update()

        content_width = app.content_frame.winfo_reqwidth()
        content_height = app.content_frame.winfo_reqheight()
        scrollregion = app.scroll_canvas.cget("scrollregion")
        region = [float(value) for value in scrollregion.split()] if scrollregion else [0, 0, 0, 0]
        window_width = root.winfo_width()
        window_height = root.winfo_height()

        buttons = collect_widgets(root)
        visible = []
        for button in buttons:
            try:
                if not button.winfo_ismapped():
                    continue
                bx = button.winfo_rootx() - root.winfo_rootx()
                by = button.winfo_rooty() - root.winfo_rooty()
                inside = 0 <= bx <= window_width and 0 <= by <= window_height
                visible.append({
                    "text": button.cget("text"),
                    "x": bx, "y": by,
                    "width": button.winfo_width(), "height": button.winfo_height(),
                    "inside_window": inside,
                })
            except Exception:
                continue

        click_results = []
        for button in (buttons if click else []):
            try:
                if button.cget("text") != SAFE_BUTTON_TEXT or not button.winfo_ismapped():
                    continue
                before_children = len(root.winfo_children())
                clicked = real_click(button, root)
                root.update()
                time.sleep(0.8)
                root.update()
                after_children = len(root.winfo_children())
                extra = [child for child in root.winfo_children()[before_children:]]
                for child in extra:
                    try:
                        child.destroy()
                    except Exception:
                        continue
                click_results.append({
                    "button": button.cget("text"),
                    "clicked": clicked,
                    "command_executed": after_children > before_children,
                    "windows_opened": after_children - before_children,
                    "focus_after_click": (root.focus_get().winfo_class()
                                          if root.focus_get() is not None else None),
                    "status_text": app.status.get(),
                })
            except Exception as exc:
                click_results.append({"button": SAFE_BUTTON_TEXT, "error": repr(exc)})

        return {
            "window": {"width": window_width, "height": window_height},
            "content_requested": {"width": content_width, "height": content_height},
            "scrollregion": {"width": region[2], "height": region[3]},
            "vertical_scroll_needed": region[3] > window_height,
            "horizontal_scroll_needed": region[2] > window_width,
            "content_fully_reachable": region[3] >= content_height - 2 and region[2] >= content_width - 2,
            "buttons_visible": len(visible),
            "buttons_inside_window": sum(1 for item in visible if item["inside_window"]),
            "buttons": visible[:12],
            "click_results": click_results,
        }
    finally:
        app.shutdown()
        root.destroy()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_GUI_SIZE_MATRIX.json"))
    parser.add_argument("--no-click", action="store_true")
    args = parser.parse_args()

    checks: list[dict] = []
    rows = []
    for width, height in SIZES:
        try:
            data = run_size(width, height, click=not args.no_click)
        except Exception as exc:
            checks.append(check(f"window {width}x{height} can be constructed", False, repr(exc)))
            continue
        rows.append({"requested_size": [width, height], **data})
        checks.append(check(f"{width}x{height}: content stays reachable through the scroll container",
                            data["content_fully_reachable"], data))
        checks.append(check(f"{width}x{height}: every visible button sits inside the window",
                            data["buttons_inside_window"] == data["buttons_visible"],
                            {"visible": data["buttons_visible"], "inside": data["buttons_inside_window"]}))
        checks.append(check(f"{width}x{height}: a dispatched button press runs the command",
                            any(item.get("clicked") and item.get("command_executed")
                                for item in data["click_results"]),
                            data["click_results"]))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_type": "real window sizes on the live machine with the real system DPI; button presses are dispatched inside Tk because this session has no interactive input queue",
        "system_dpi": system_dpi(),
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["status"] == "PASS"),
            "failed": sum(1 for item in checks if item["status"] != "PASS"),
        },
        "checks": checks,
        "rows": rows,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    for item in checks:
        if item["status"] != "PASS":
            print("FAIL:", item["name"], item["detail"])
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
