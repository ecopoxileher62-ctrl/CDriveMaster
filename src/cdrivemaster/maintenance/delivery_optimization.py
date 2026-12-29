from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone

CONFIRM_TOKEN = "CLEAR_DELIVERY_OPTIMIZATION_CACHE"
POWERSHELL_SCRIPT = (
    "$ErrorActionPreference = 'Stop'; "
    "Import-Module DeliveryOptimization -ErrorAction Stop; "
    "Delete-DeliveryOptimizationCache -Force -ErrorAction Stop; "
    "Write-Output 'DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED'"
)
COMMAND_CANDIDATES = ("powershell.exe", "pwsh.exe")


def _is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _find_powershell(which=shutil.which) -> str | None:
    for name in COMMAND_CANDIDATES:
        found = which(name)
        if found:
            return found
    return None


def _run_powershell(script: str, *, runner=subprocess.run, executable: str | None = None,
                    timeout: int = 1800) -> dict:
    shell = executable or _find_powershell()
    if not shell:
        raise FileNotFoundError("未找到 PowerShell；未执行任何操作")
    command = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]
    cp = runner(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, check=False, shell=False,
    )
    return {
        "command": command,
        "returncode": int(cp.returncode),
        "stdout": cp.stdout or "",
        "stderr": cp.stderr or "",
    }


def clear_delivery_optimization_cache(
    *,
    confirmation: str = "",
    runner=subprocess.run,
    executable: str | None = None,
    is_windows: bool | None = None,
    admin_check=None,
    free_space_reader=shutil.disk_usage,
    system_root: str = "C:\\",
) -> dict:
    """Clear only Delivery Optimization's managed cache via Microsoft's PowerShell cmdlet."""
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    if not windows:
        raise OSError("Delivery Optimization 缓存维护仅支持 Windows 10/11")
    checker = admin_check or _is_admin
    if not checker():
        raise PermissionError("该系统缓存维护需要管理员权限；本工具不会自动提权")
    before = int(free_space_reader(system_root).free)
    result = _run_powershell(
        POWERSHELL_SCRIPT, runner=runner, executable=executable, timeout=1800
    )
    after = int(free_space_reader(system_root).free)
    success_marker = "DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED" in result["stdout"]
    succeeded = result["returncode"] == 0 and success_marker
    return {
        "schema": "cdrivemaster.delivery-optimization-cache-cleanup.v1",
        "status": "SUCCEEDED" if succeeded else "FAILED",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "free_before_bytes": before,
        "free_after_bytes": after,
        "measured_net_free_delta_bytes": after - before,
        "command": result["command"],
        "returncode": result["returncode"],
        "stdout": result["stdout"],
        "stderr": result["stderr"],
        "success_marker_seen": success_marker,
        "scope": "仅 Windows Delivery Optimization 管理的缓存",
        "other_windows_update_data_touched": False,
        "personal_files_touched": False,
        "rollback_guaranteed": False,
        "notice": (
            "通过 Windows DeliveryOptimization 模块的 Delete-DeliveryOptimizationCache 官方 cmdlet 清理。"
            "不直接删除缓存目录；此操作不保证可撤销，实际释放量以卷级净空间变化为准。"
        ),
    }
