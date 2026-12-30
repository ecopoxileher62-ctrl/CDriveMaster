"""Check whether content inside the nested notebooks stays reachable.

The dashboard is built from an outer notebook with four work areas, and each
work area holds a second notebook.  A ttk notebook only reserves room for the
tab that is visible, so when a tab needs more height than the notebook was
given, the overflow is clipped and cannot be scrolled to.  The outer canvas
scrolls the whole page, but it cannot reach content that the inner notebook
already cut off.

This check drives the real application at several widths and compares the
requested height of every tab with the height the notebook actually granted
it.  A tab that needs more room than it was given is a clipped, unreachable
control.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

WIDTHS = (1920, 1600, 1366, 1200)


def inspect(width: int, height: int = 1080) -> dict:
    import tkinter as tk

    from cdrivemaster.gui import CDriveMasterApp

    root = tk.Tk()
    app = None
    try:
        app = CDriveMasterApp(root)
        root.geometry(f"{width}x{height}+0+0")
        root.update_idletasks()
        root.update()
        time.sleep(0.6)
        root.update()

        problems = []
        for outer_index, outer_tab in enumerate(app.notebook.tabs()):
            app.notebook.select(outer_tab)
            root.update_idletasks()
            root.update()
            time.sleep(0.25)
            root.update()
            for area in app.notebook.winfo_children():
                for inner in area.winfo_children():
                    if inner.winfo_class() != "TNotebook":
                        continue
                    for inner_tab in inner.tabs():
                        inner.select(inner_tab)
                        root.update_idletasks()
                        root.update()
                        time.sleep(0.15)
                        root.update()
                        # A ttk notebook keeps one frame per tab; the frame of
                        # the selected tab is the last child of the notebook.
                        frames = [w for w in inner.winfo_children()
                                  if w.winfo_class() in ("Frame", "TFrame")]
                        if not frames:
                            continue
                        frame = frames[inner.index(inner_tab)]
                        required = frame.winfo_reqheight()
                        granted = inner.winfo_height()
                        # The notebook header takes a few pixels.
                        available = granted - 28
                        # A tab that is not on screen has no real height yet,
                        # so only the tab that is actually displayed can be
                        # judged for clipping.
                        if not frame.winfo_ismapped():
                            continue
                        if required > available + 2:
                            problems.append({
                                "outer_tab": app.notebook.tab(outer_tab, "text"),
                                "inner_tab": inner.tab(inner_tab, "text"),
                                "required_height": required,
                                "granted_height": granted,
                                "clipped_by": required - available,
                            })
        return {
            "width": width,
            "height": height,
            "status": "FAIL" if problems else "PASS",
            "clipped_tabs": problems,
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


def main() -> int:
    results = []
    for width in WIDTHS:
        print("inspecting width", width, flush=True)
        try:
            results.append(inspect(width))
        except Exception as exc:
            results.append({"width": width, "status": "FAIL", "error": repr(exc)})
    failed = [r for r in results if r.get("status") != "PASS"]
    payload = {
        "results": results,
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "failed_widths": [r.get("width") for r in failed],
        },
    }
    output = REPO / "docs" / "G8.4_NOTEBOOK_CLIPPING_REPORT.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    for item in results:
        for problem in item.get("clipped_tabs", [])[:6]:
            print("  width", item["width"], problem["outer_tab"], "/", problem["inner_tab"],
                  "needs", problem["required_height"], "got", problem["granted_height"],
                  "clipped", problem["clipped_by"])
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
