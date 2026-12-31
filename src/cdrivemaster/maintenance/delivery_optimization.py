from __future__ import annotations

import os
import shutil
import subprocess
from .system_cleanup import run_journaled_cleanup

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
    free_space_reader=None,
    system_root: str | None = None,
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
    shell = executable or _find_powershell()
    if not shell:
        raise FileNotFoundError("未找到 PowerShell；未执行任何操作")
    command = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_SCRIPT]
    def succeeded(result):
        return (result["returncode"] == 0 and
                "DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED" in result["stdout"].splitlines())
    result = run_journaled_cleanup(
        operation="DELIVERY_OPTIMIZATION_CACHE_CLEANUP", command=command,
        invoke=lambda: _run_powershell(POWERSHELL_SCRIPT, runner=runner, executable=shell, timeout=1800),
        success=succeeded, confirmation=CONFIRM_TOKEN, system_root=system_root,
        free_space_reader=free_space_reader)
    return {
        **result,
        "schema": "cdrivemaster.delivery-optimization-cache-cleanup.v1",
        "success_marker_seen": "DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED" in result["stdout"].splitlines(),
        "scope": "仅 Windows Delivery Optimization 管理的缓存",
        "other_windows_update_data_touched": False,
        "personal_files_touched": False,
        "rollback_guaranteed": False,
        "notice": (
            "通过 Windows DeliveryOptimization 模块的 Delete-DeliveryOptimizationCache 官方 cmdlet 清理。"
            "不直接删除缓存目录；此操作不保证可撤销，系统卷净变化可能受同期活动影响；若缓存位于其他卷，不能据此计算其释放量。超时或日志异常时先检查系统维护状态，不要立即重试。"
        ),
    }
