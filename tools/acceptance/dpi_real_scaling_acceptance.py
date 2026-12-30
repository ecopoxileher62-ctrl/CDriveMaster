"""Measure the interface in processes that really see a different DPI.

Windows 11 keeps the per monitor scale in the display driver and ignores the
registry value for a process that is already running, so a single process
cannot observe a scale change it made itself.  This driver therefore runs one
child process per scale factor: the parent writes the scale, the child starts
afterwards and reports the DPI the system really gave it.

The report distinguishes the two things that must not be confused: the scale
that was requested and the DPI the process actually received.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

DPI_VALUES = {100: 96, 125: 120, 150: 144, 175: 168, 200: 192}
WIDTHS = (1920, 1366)


def _powershell(script: str, timeout: int = 60) -> dict:
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)
    return {"exit_code": proc.returncode, "output": (proc.stdout or "").strip()}


def apply_scale(dpi: int) -> dict:
    return _powershell(
        "$ErrorActionPreference='SilentlyContinue'; "
        "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name LogPixels -Value " + str(dpi) + "; "
        "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name Win8DpiScaling -Value 0; "
        "Set-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' -Name AppliedDPI -Value " + str(dpi) + "; "
        "'applied'"
    )


def restore_scale() -> dict:
    return _powershell(
        "$ErrorActionPreference='SilentlyContinue'; "
        "Remove-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name LogPixels; "
        "Remove-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop' -Name Win8DpiScaling; "
        "Remove-ItemProperty -Path 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' -Name AppliedDPI; "
        "'restored'"
    )


def read_scale() -> dict:
    return _powershell(
        "$d = Get-ItemProperty 'HKCU:\\Control Panel\\Desktop' -ErrorAction SilentlyContinue; "
        "$m = Get-ItemProperty 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' -ErrorAction SilentlyContinue; "
        "[ordered]@{ LogPixels = $d.LogPixels; Win8DpiScaling = $d.Win8DpiScaling; "
        "AppliedDPI = $m.AppliedDPI } | ConvertTo-Json -Compress"
    )


def measure_child(percent: int, width: int, height: int) -> dict:
    """Start the application in this fresh process and measure it."""
    import tkinter as tk

    from cdrivemaster.gui import CDriveMasterApp

    root = tk.Tk()
    app = None
    try:
        app = CDriveMasterApp(root)
        root.geometry(f"{width}x{height}+0+0")
        root.update_idletasks()
        root.update()
        time.sleep(0.8)
        root.update()

        import ctypes
        from ctypes import wintypes
        hwnd = int(str(root.frame()), 16)
        try:
            dpi = int(ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd)))
        except Exception:
            dpi = None
        try:
            system_dpi = int(ctypes.windll.user32.GetDpiForSystem())
        except Exception:
            system_dpi = None
        try:
            tk_scaling = round(float(root.tk.call("tk", "scaling")), 4)
        except Exception:
            tk_scaling = None

        win_w = root.winfo_width()
        win_h = root.winfo_height()
        requested = [root.winfo_reqwidth(), root.winfo_reqheight()]

        canvas = getattr(app, "scroll_canvas", None)
        scroll_ok = True
        scroll_state = None
        if canvas is not None:
            try:
                canvas.yview_moveto(1.0)
                root.update_idletasks()
                root.update()
                scroll_state = list(canvas.yview())
                scroll_ok = bool(scroll_state and scroll_state[1] >= 0.999)
                canvas.yview_moveto(0.0)
                root.update_idletasks()
            except Exception as exc:
                scroll_ok = False
                scroll_state = repr(exc)

        outside = []
        visible_buttons = 0
        for widget in _walk(root):
            try:
                if not widget.winfo_ismapped():
                    continue
                if widget.winfo_class() in ("Button", "TButton"):
                    visible_buttons += 1
                x = widget.winfo_rootx() - root.winfo_rootx()
                y = widget.winfo_rooty() - root.winfo_rooty()
                w = widget.winfo_width()
                h = widget.winfo_height()
                if _inside(widget, canvas):
                    continue
                if x < 0 or y < 0 or x + w > win_w or y + h > win_h:
                    outside.append({"class": widget.winfo_class(),
                                    "text": _text_of(widget), "box": [x, y, w, h]})
            except Exception:
                continue

        return {
            "status": "PASS" if not outside and scroll_ok else "FAIL",
            "requested_scale_percent": percent,
            "window_width": width,
            "reported_window_dpi": dpi,
            "reported_system_dpi": system_dpi,
            "tk_scaling": tk_scaling,
            "window_size": [win_w, win_h],
            "requested_size": requested,
            "content_taller_than_window": requested[1] > win_h,
            "visible_buttons": visible_buttons,
            "controls_outside_the_window": outside,
            "scroll_reaches_the_end": scroll_ok,
            "scroll_state": scroll_state,
        }
    finally:
        if app is not None:
            try:
                app.shutdown()
            except Exception:
                pass
        try:
            root.destroy()
        except Exception:
            pass


def _walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from _walk(child)


def _inside(widget, ancestor) -> bool:
    if ancestor is None:
        return False
    try:
        return str(widget).startswith(str(ancestor) + ".")
    except Exception:
        return False


def _text_of(widget) -> str:
    try:
        return str(widget.cget("text"))
    except Exception:
        return ""


def child_run(percent: int, width: int, height: int, output: str) -> int:
    payload = {
        "requested_scale_percent": percent,
        "window_width": width,
        "registry_scale": read_scale()["output"],
        "measured": measure_child(percent, width, height),
    }
    Path(output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["measured"], ensure_ascii=False))
    return 0 if payload["measured"]["status"] == "PASS" else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.4_DPI_REAL_ACCEPTANCE_REPORT.json"))
    parser.add_argument("--scales", default="100,125,150,200")
    parser.add_argument("--widths", default="1920,1366")
    parser.add_argument("--child", action="store_true", help="internal: run one measurement")
    parser.add_argument("--percent", type=int, default=100)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    args = parser.parse_args()

    if args.child:
        return child_run(args.percent, args.width, args.height, args.output)

    scales = [int(x) for x in args.scales.split(",") if x.strip()]
    widths = [int(x) for x in args.widths.split(",") if x.strip()]
    results = []
    try:
        for percent in scales:
            dpi = DPI_VALUES[percent]
            applied = apply_scale(dpi)
            time.sleep(1.0)
            registry = read_scale()
            for width in widths:
                print(f"measuring {percent} percent at {width} pixels", flush=True)
                out = REPO / "docs" / f"dpi-child-{percent}-{width}.json"
                proc = subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), "--child",
                     "--percent", str(percent), "--width", str(width),
                     "--height", "1080", "--output", str(out)],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=300, cwd=str(REPO),
                    env={**os.environ, "PYTHONPATH": str(REPO / "src")},
                )
                entry = {
                    "requested_scale_percent": percent,
                    "requested_dpi": dpi,
                    "window_width": width,
                    "scale_change": applied,
                    "registry_after_change": registry["output"],
                    "child_exit_code": proc.returncode,
                }
                try:
                    entry.update(json.loads(out.read_text(encoding="utf-8"))["measured"])
                except Exception:
                    entry["status"] = "FAIL"
                    entry["error"] = (proc.stdout or proc.stderr or "")[-600:]
                results.append(entry)
                try:
                    out.unlink()
                except Exception:
                    pass
    finally:
        restore_scale()

    failed = [r for r in results if r.get("status") != "PASS"]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": "one fresh process per scale factor; the registry scale is written "
                  "before the child starts and the DPI the child received is measured",
        "results": results,
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "failed_combinations": [f"{r['requested_scale_percent']}%@{r['window_width']}"
                                    for r in failed],
        },
        "restored_scale": read_scale()["output"],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
