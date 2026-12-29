from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ANALYZE_COMMAND = [
    "dism.exe", "/Online", "/Cleanup-Image", "/AnalyzeComponentStore"
]
CLEANUP_COMMAND = [
    "dism.exe", "/Online", "/Cleanup-Image", "/StartComponentCleanup"
]
CONFIRM_TOKEN = "RUN_DISM_COMPONENT_CLEANUP"


def _is_admin() -> bool:
    if __import__("os").name != "nt":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run(command: list[str], runner=subprocess.run, timeout: int = 1800) -> dict:
    cp = runner(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, check=False, shell=False,
    )
    return {
        "returncode": int(cp.returncode),
        "stdout": cp.stdout or "",
        "stderr": cp.stderr or "",
        "command": list(command),
    }


def analyze_component_store(*, runner=subprocess.run, is_windows: bool | None = None,
                            admin_check=None, free_space_reader=shutil.disk_usage,
                            system_root: str = "C:\\") -> dict:
    """Read-only DISM component-store analysis; never runs cleanup."""
    windows = (__import__("os").name == "nt") if is_windows is None else bool(is_windows)
    if not windows:
        raise OSError("Windows 组件存储分析仅支持 Windows 10/11")
    checker = admin_check or _is_admin
    if not checker():
        raise PermissionError("DISM 组件存储分析需要管理员权限；本工具不会自动提权")
    before = int(free_space_reader(system_root).free)
    result = _run(ANALYZE_COMMAND, runner=runner)
    after = int(free_space_reader(system_root).free)
    return {
        "schema": "cdrivemaster.dism-component-store-analysis.v1",
        "status": "ANALYZED" if result["returncode"] == 0 else "ANALYSIS_FAILED",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "free_before_bytes": before,
        "free_after_bytes": after,
        "analysis_side_effect_free_expected": True,
        "command": result["command"],
        "returncode": result["returncode"],
        "stdout": result["stdout"],
        "stderr": result["stderr"],
        "cleanup_executed": False,
        "notice": "只执行 DISM /AnalyzeComponentStore，不执行清理；输出原样保留，避免依赖系统语言解析文本。",
    }


def run_component_store_cleanup(*, confirmation: str = "", runner=subprocess.run,
                                 is_windows: bool | None = None, admin_check=None,
                                 free_space_reader=shutil.disk_usage,
                                 system_root: str = "C:\\") -> dict:
    """Run Microsoft's standard component cleanup; deliberately excludes /ResetBase."""
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    windows = (__import__("os").name == "nt") if is_windows is None else bool(is_windows)
    if not windows:
        raise OSError("组件存储清理仅支持 Windows 10/11")
    checker = admin_check or _is_admin
    if not checker():
        raise PermissionError("DISM 组件存储清理需要管理员权限；本工具不会自动提权")
    before = int(free_space_reader(system_root).free)
    result = _run(CLEANUP_COMMAND, runner=runner, timeout=3600)
    after = int(free_space_reader(system_root).free)
    return {
        "schema": "cdrivemaster.dism-component-store-cleanup.v1",
        "status": "SUCCEEDED" if result["returncode"] == 0 else "FAILED",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "free_before_bytes": before,
        "free_after_bytes": after,
        "measured_net_free_delta_bytes": after - before,
        "command": result["command"],
        "returncode": result["returncode"],
        "stdout": result["stdout"],
        "stderr": result["stderr"],
        "reset_base_used": False,
        "windows_update_cache_deleted_by_this_action": False,
        "notice": (
            "调用 Windows DISM 标准 /StartComponentCleanup，不使用 /ResetBase。"
            "这是系统维护操作，不能保证可撤销；空间变化为卷级实测净变化，可能受同期系统活动影响。"
        ),
    }
