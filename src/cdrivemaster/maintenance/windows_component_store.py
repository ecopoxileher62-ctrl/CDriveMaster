from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from cdrivemaster.system_change_journal import persist_system_change_record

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
    before_state = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "system_root": str(system_root),
        "free_before_bytes": before,
        "command": list(CLEANUP_COMMAND),
    }
    journal = persist_system_change_record(
        operation="DISM_COMPONENT_STORE_CLEANUP",
        phase="PREPARED",
        status="PENDING",
        before=before_state,
        details={"requires_confirmation": CONFIRM_TOKEN, "reversible": False, "reset_base_used": False},
    )
    try:
        result = _run(CLEANUP_COMMAND, runner=runner, timeout=3600)
        after = int(free_space_reader(system_root).free)
        status = "SUCCEEDED" if result["returncode"] == 0 else "FAILED"
        journal_final = persist_system_change_record(
            operation="DISM_COMPONENT_STORE_CLEANUP",
            phase="COMPLETED" if status == "SUCCEEDED" else "NEEDS_REVIEW",
            status=status,
            before=before_state,
            after={
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "free_after_bytes": after,
                "measured_net_free_delta_bytes": after - before,
                "returncode": result["returncode"],
                "stdout": result["stdout"][-3000:],
                "stderr": result["stderr"][-2000:],
            },
            details={
                "record_id": journal["record_id"],
                "requires_confirmation": CONFIRM_TOKEN,
                "reversible": False,
                "reset_base_used": False,
            },
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.dism-component-store-cleanup.v1",
            "status": status,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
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
    except (subprocess.TimeoutExpired, OSError) as exc:
        status = "TIMEOUT_OR_STILL_RUNNING" if isinstance(exc, subprocess.TimeoutExpired) else "LAUNCH_FAILED"
        journal_final = persist_system_change_record(
            operation="DISM_COMPONENT_STORE_CLEANUP",
            phase="INTERRUPTED" if status == "TIMEOUT_OR_STILL_RUNNING" else "COMPLETED",
            status=status,
            before=before_state,
            details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.dism-component-store-cleanup.v1",
            "status": status,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "free_before_bytes": before,
            "free_after_bytes": None,
            "measured_net_free_delta_bytes": None,
            "command": list(CLEANUP_COMMAND),
            "returncode": None,
            "stdout": "",
            "stderr": repr(exc),
            "reset_base_used": False,
            "windows_update_cache_deleted_by_this_action": False,
            "notice": "命令未正常完成；不要重复启动 DISM 清理，先检查系统维护状态与 CBS 日志。",
        }
