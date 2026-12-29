from __future__ import annotations

import os
import json
import shutil
import subprocess
from datetime import datetime, timezone

from cdrivemaster.system_change_journal import persist_system_change_record

CONFIRM_TOKEN = "CREATE-RESTORE-POINT"
PLAN_SCHEMA = "cdrivemaster.restore-point-plan.v1"
RESULT_SCHEMA = "cdrivemaster.restore-point-result.v1"


def build_restore_point_plan(*, is_windows: bool | None = None) -> dict:
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "supported": windows,
        "read_only": True,
        "execution_enabled": windows,
        "requires_administrator": True,
        "requires_explicit_confirmation": CONFIRM_TOKEN,
        "operation": "Checkpoint-Computer -RestorePointType MODIFY_SETTINGS",
        "impact": "创建一个新的系统还原点，不删除旧还原点，不调整系统保护配额。",
        "limitations": [
            "必须已启用系统保护；本工具不会擅自开启或更改系统保护。",
            "Windows 可能限制短时间内重复创建还原点。",
            "还原点不是个人文件备份，不能替代独立备份。",
        ],
    }


def create_restore_point(
    plan: dict,
    *,
    confirmation: str = "",
    runner=subprocess.run,
    admin_check=None,
    timeout: int = 120,
) -> dict:
    if plan.get("schema") != PLAN_SCHEMA or plan.get("supported") is not True:
        raise ValueError("还原点创建计划无效或当前平台不支持")
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if os.name != "nt":
        raise OSError("系统还原点创建仅支持 Windows")
    if admin_check is None:
        import ctypes
        try:
            admin_check = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin_check = lambda: False
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")

    before_state = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "system_protection_modified": False,
        "old_restore_points_deleted": 0,
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="CREATE_SYSTEM_RESTORE_POINT",
        phase="PREPARED",
        status="PENDING",
        before=before_state,
        details={"requires_confirmation": CONFIRM_TOKEN, "restore_point_is_not_file_backup": True},
    )
    powershell = shutil.which("powershell.exe") or "powershell.exe"
    script = (
        "$ErrorActionPreference='Stop'; "
        "Checkpoint-Computer -Description 'CDriveMaster Pre-change Restore Point' "
        "-RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop; "
        "Get-ComputerRestorePoint | "
        "Sort-Object SequenceNumber -Descending | Select-Object -First 1 "
        "SequenceNumber,Description,CreationTime,RestorePointType | ConvertTo-Json -Compress"
    )
    try:
        cp = runner(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False,
        )
        success = cp.returncode == 0
        restore_point = None
        verification_error = None
        if success:
            try:
                restore_point = json.loads(cp.stdout or "")
                if isinstance(restore_point, list):
                    restore_point = restore_point[0] if restore_point else None
                if not isinstance(restore_point, dict) or not (
                    restore_point.get("SequenceNumber") or restore_point.get("sequenceNumber")
                ):
                    raise ValueError("Windows 命令返回成功，但没有可核验的还原点序列号")
            except (json.JSONDecodeError, ValueError, TypeError, IndexError) as exc:
                success = False
                restore_point = None
                verification_error = repr(exc)
        final_status = "SUCCEEDED" if success else ("UNVERIFIED" if cp.returncode == 0 else "FAILED")
        after_state = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "restore_point": restore_point,
            "verification_error": verification_error,
            "exit_code": int(cp.returncode),
        }
        journal_final = persist_system_change_record(
            operation="CREATE_SYSTEM_RESTORE_POINT",
            phase="COMPLETED" if success else "NEEDS_REVIEW",
            status=final_status,
            before=before_state,
            after=after_state,
            details={"record_id": journal["record_id"],
                     "stdout": (cp.stdout or "")[-3000:],
                     "stderr": (cp.stderr or "")[-2000:]},
            record_id=journal["record_id"],
        )
        return {
            "schema": RESULT_SCHEMA,
            "status": final_status,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "restore_point": restore_point,
            "verification_error": verification_error,
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-6000:],
            "stderr": (cp.stderr or "")[-3000:],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "shell": False,
            "old_restore_points_deleted": 0,
            "system_protection_changed": False,
            "notice": (
                "已创建并取得还原点序列号；仍请在系统保护界面确认。还原点不替代个人文件备份。"
                if success else
                ("Windows 命令返回成功，但未取得可核验的还原点序列号；请在系统保护界面人工确认，不能视为已验证成功。"
                 if final_status == "UNVERIFIED" else
                 "创建失败。常见原因包括系统保护未启用、权限不足或 Windows 创建频率限制；未修改系统保护配置。")
            ),
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="CREATE_SYSTEM_RESTORE_POINT",
            phase="INTERRUPTED",
            status="TIMEOUT",
            before=before_state,
            details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": RESULT_SCHEMA,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "status": "TIMEOUT",
            "error": repr(exc),
            "old_restore_points_deleted": 0,
            "system_protection_changed": False,
            "notice": "创建命令超时；请先检查系统还原点列表，不要立即重复创建。",
        }
