from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone


def _parse_dism_analysis(output: str) -> dict:
    """
    Parse DISM /AnalyzeComponentStore summary conservatively.
    Values are retained as text when locale-specific parsing is uncertain.
    """
    import re
    fields = {
        "component_store_size": r"Component Store \(WinSxS\) information\s*:\s*([\s\S]*?)(?:Windows Explorer Reported Size|$)",
        "windows_explorer_size": r"Windows Explorer Reported Size\s*:\s*([^\r\n]+)",
        "actual_size": r"Actual Size of Component Store\s*:\s*([^\r\n]+)",
        "shared_with_windows": r"Shared with Windows\s*:\s*([^\r\n]+)",
        "backups_and_disabled_features": r"Backups and Disabled Features\s*:\s*([^\r\n]+)",
        "cache_and_temporary_data": r"Cache and Temporary Data\s*:\s*([^\r\n]+)",
        "number_of_reclaimable_packages": r"Number of Reclaimable Packages\s*:\s*([^\r\n]+)",
        "component_store_cleanup_recommended": r"Component Store Cleanup Recommended\s*:\s*([^\r\n]+)",
    }
    result = {}
    for key, pattern in fields.items():
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            value = match.group(1).strip()
            if key == "component_store_size":
                continue
            result[key] = value
    recommendation = result.get("component_store_cleanup_recommended", "")
    if recommendation:
        lowered = recommendation.casefold()
        if lowered in {"yes", "是", "true"}:
            result["cleanup_recommended"] = True
        elif lowered in {"no", "否", "false"}:
            result["cleanup_recommended"] = False
        else:
            result["cleanup_recommended"] = None
    count = result.get("number_of_reclaimable_packages")
    if count:
        m = re.search(r"\d+", count.replace(",", ""))
        result["reclaimable_package_count"] = int(m.group()) if m else None
    return result


def analyze_component_store(*, runner=subprocess.run, timeout: int = 120,
                            is_windows: bool | None = None) -> dict:
    """Run DISM's documented read-only AnalyzeComponentStore operation.

    The timeout is deliberately short: while Windows is waiting for a reboot
    the component store can be re-evaluated for a very long time, and a read
    only diagnostic must never block the interface for half an hour.
    """
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    if not windows:
        return {
            "schema": "cdrivemaster.component-store-analysis.v1",
            "status": "UNSUPPORTED_PLATFORM", "read_only": True,
            "execution_performed": False, "cleanup_performed": False,
        }
    exe = shutil.which("dism.exe") or "dism.exe"
    argv = [exe, "/Online", "/Cleanup-Image", "/AnalyzeComponentStore"]
    started = datetime.now(timezone.utc).isoformat()
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        output = (cp.stdout or "") + "\n" + (cp.stderr or "")
        return {
            "schema": "cdrivemaster.component-store-analysis.v1",
            "status": "SUCCEEDED" if cp.returncode == 0 else "FAILED",
            "started_at": started,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "exit_code": cp.returncode,
            "analysis": _parse_dism_analysis(output),
            "raw_output": output[-20000:],
            "command": argv[1:],
            "read_only": True,
            "execution_performed": True,
            "cleanup_performed": False,
            "notice": (
                "DISM /AnalyzeComponentStore 仅分析组件存储，不执行清理。"
                "Explorer 显示大小可能包含硬链接重复统计；不得将其视为可释放空间。"
                "若系统正等待重启，DISM 可能变慢，超时后本工具会如实报告超时而不是继续等待。"
            ),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "schema": "cdrivemaster.component-store-analysis.v1",
            "status": "TIMEOUT",
            "started_at": started, "error": repr(exc),
            "read_only": True, "cleanup_performed": False,
            "notice": (
                "DISM 分析超时，未能取得组件存储结果；未执行任何清理。"
                "系统等待重启或被后台更新占用时 DISM 可能明显变慢，可重启后重新体检。"
            ),
        }
    except OSError as exc:
        return {
            "schema": "cdrivemaster.component-store-analysis.v1",
            "status": "LAUNCH_FAILED",
            "started_at": started, "error": repr(exc),
            "read_only": True, "cleanup_performed": False,
        }
