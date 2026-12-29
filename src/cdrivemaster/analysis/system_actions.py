from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from cdrivemaster.system_change_journal import persist_system_change_record

CONFIRM_TOKEN = "CLEAN-WINSXS"


def _is_admin() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _free_bytes(root: str = r"C:\\") -> int | None:
    try:
        return int(shutil.disk_usage(root).free)
    except OSError:
        return None


def build_component_cleanup_plan(root: str = r"C:\\") -> dict:
    """
    Build a transparent action plan. No DISM mutation is performed.
    Savings are deliberately unknown until the OS operation completes.
    """
    return {
        "schema": "cdrivemaster.winsxs-cleanup-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": "Windows component store (WinSxS)",
        "root": str(Path(root)),
        "operation": [
            "dism.exe", "/Online", "/Cleanup-Image",
            "/StartComponentCleanup", "/NoRestart"
        ],
        "reset_base": False,
        "estimated_reclaim_bytes": None,
        "pre_operation_free_bytes": _free_bytes(root),
        "requires_windows": True,
        "requires_administrator": True,
        "requires_explicit_confirmation": CONFIRM_TOKEN,
        "reversible": False,
        "risk": "中",
        "impact": (
            "由 DISM 清理被取代的组件版本；可能减少部分更新回退空间。"
            "不使用 /ResetBase，不直接删除 WinSxS 文件。该维护操作本身不能由本工具撤销。"
        ),
        "preconditions": [
            "已完成重要文件备份",
            "Windows 更新/维护当前没有进行中",
            "设备接通稳定电源",
            "确认需要保留的更新回退能力及企业维护策略",
        ],
        "execution_enabled": False,
        "notice": "计划生成只读；预计释放量未知，不根据 WinSxS 文件夹表观大小虚报收益。",
    }


def execute_component_cleanup(
    plan: dict,
    confirmation: str = "",
    runner=subprocess.run,
    admin_check=_is_admin,
    timeout: int = 3600,
) -> dict:
    """
    Execute only the fixed DISM StartComponentCleanup operation.
    No /ResetBase, no direct filesystem deletion, no automatic reboot.
    This action is not reversible; caller must present the impact and obtain consent.
    """
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if plan.get("schema") != "cdrivemaster.winsxs-cleanup-plan.v1":
        raise ValueError("清理计划格式不正确")
    if os.name != "nt":
        raise OSError("WinSxS 清理仅支持 Windows")
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")
    if plan.get("reset_base") is not False:
        raise ValueError("拒绝执行包含 /ResetBase 的计划")

    root = plan.get("root", r"C:\\")
    before = _free_bytes(root)
    argv = [
        shutil.which("dism.exe") or "dism.exe",
        "/Online", "/Cleanup-Image", "/StartComponentCleanup", "/NoRestart"
    ]
    started = datetime.now(timezone.utc).isoformat()
    before_state = {
        "captured_at": started,
        "root": str(root),
        "free_bytes": before,
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="DISM_COMPONENT_CLEANUP",
        phase="PREPARED",
        status="PENDING",
        before=before_state,
        details={"requires_confirmation": CONFIRM_TOKEN, "reversible": False, "reset_base_used": False},
    )
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        after = _free_bytes(root)
        status = "SUCCEEDED" if cp.returncode == 0 else "FAILED"
        journal_final = persist_system_change_record(
            operation="DISM_COMPONENT_CLEANUP",
            phase="COMPLETED" if cp.returncode == 0 else "NEEDS_REVIEW",
            status=status,
            before=before_state,
            after={
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "exit_code": int(cp.returncode),
                "free_after_bytes": after,
                "actual_free_space_delta_bytes": (
                    after - before if before is not None and after is not None else None
                ),
                "stdout": (cp.stdout or "")[-3000:],
                "stderr": (cp.stderr or "")[-2000:],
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
            "schema": "cdrivemaster.winsxs-cleanup-result.v1",
            "status": status,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "started_at": started,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-16000:],
            "stderr": (cp.stderr or "")[-6000:],
            "free_before_bytes": before,
            "free_after_bytes": after,
            "actual_free_space_delta_bytes": (
                after - before if before is not None and after is not None else None
            ),
            "reboot_required": None,
            "reversible": False,
            "command": argv[1:],
            "notice": "实际 C 盘空闲空间变化包含同期系统活动影响，不等同于 DISM 单独回收量。",
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="DISM_COMPONENT_CLEANUP",
            phase="INTERRUPTED",
            status="TIMEOUT_OR_STILL_RUNNING",
            before=before_state,
            details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.winsxs-cleanup-result.v1",
            "status": "TIMEOUT_OR_STILL_RUNNING",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "started_at": started,
            "error": repr(exc),
            "free_before_bytes": before,
            "free_after_bytes": _free_bytes(root),
            "reversible": False,
            "notice": "不要重复启动清理；先检查 DISM/CBS 日志和系统维护状态。",
        }
    except OSError as exc:
        journal_final = persist_system_change_record(
            operation="DISM_COMPONENT_CLEANUP",
            phase="COMPLETED",
            status="LAUNCH_FAILED",
            before=before_state,
            details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.winsxs-cleanup-result.v1",
            "status": "LAUNCH_FAILED",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "started_at": started,
            "error": repr(exc),
            "reversible": False,
        }
