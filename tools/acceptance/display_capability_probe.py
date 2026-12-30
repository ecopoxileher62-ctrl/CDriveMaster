"""Report what display options the current session really offers.

Real display scaling needs the display stack of the session.  The report
states which mechanism is available so the acceptance can use the one that
works instead of assuming one.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
from ctypes import wintypes
from pathlib import Path


def _powershell(script: str) -> str:
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
    return (proc.stdout or "").strip()


def main() -> int:
    report = {
        "system_dpi": None,
        "display_devices": [],
        "available_resolutions": [],
        "registry_scale": None,
        "registry_values": None,
        "display_config_paths": 0,
    }
    try:
        report["system_dpi"] = int(ctypes.windll.user32.GetDpiForSystem())
    except Exception as exc:
        report["system_dpi"] = repr(exc)

    report["display_devices"] = _powershell(
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate | "
        "ConvertTo-Json -Compress"
    )
    report["available_resolutions"] = _powershell(
        "Add-Type -AssemblyName System.Windows.Forms; "
        "[System.Windows.Forms.Screen]::AllScreens | "
        "Select-Object DeviceName,Bounds,Primary | ConvertTo-Json -Compress"
    )
    report["registry_values"] = _powershell(
        "$d = Get-ItemProperty 'HKCU:\\Control Panel\\Desktop' -ErrorAction SilentlyContinue; "
        "$m = Get-ItemProperty 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' -ErrorAction SilentlyContinue; "
        "[ordered]@{ LogPixels = $d.LogPixels; Win8DpiScaling = $d.Win8DpiScaling; "
        "AppliedDPI = $m.AppliedDPI; DpiValue = $d.DpiValue } | ConvertTo-Json -Compress"
    )

    # The number of active display paths tells whether DisplayConfig is
    # usable on this machine.
    try:
        user32 = ctypes.windll.user32
        count = wintypes.DWORD(0)
        modes = wintypes.DWORD(0)
        user32.GetDisplayConfigBufferSizes(2, ctypes.byref(count), ctypes.byref(modes))
        report["display_config_paths"] = int(count.value)
    except Exception as exc:
        report["display_config_paths"] = repr(exc)

    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
