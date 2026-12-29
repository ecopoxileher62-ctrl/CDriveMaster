from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime, timezone

from cdrivemaster.system_change_journal import persist_system_change_record

CONFIRM_TOKEN = "INCREASE-VSS-QUOTA"
PLAN_SCHEMA = "cdrivemaster.vss-quota-plan.v1"
RESULT_SCHEMA = "cdrivemaster.vss-quota-result.v1"


def _volume_drive(value: str) -> str:
    match = re.search(r"\(([A-Za-z]):\)", value or "")
    if not match:
        raise ValueError("无法从卷影副本卷标识中可靠识别盘符；拒绝修改")
    return match.group(1).upper() + ":"


def build_vss_quota_plan(
    *,
    entry: dict,
    desired_maximum_bytes: int,
    is_windows: bool | None = None,
) -> dict:
    """Build an increase-only VSS quota plan from a completely parsed live row."""
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    required = ("for_volume", "storage_volume", "used_bytes",
                "allocated_bytes", "maximum_bytes")
    if not isinstance(entry, dict) or not all(entry.get(k) is not None for k in required):
        raise ValueError("卷影副本配额信息不完整，不能建立修改计划")
    if entry.get("parsed") is not True:
        raise ValueError("卷影副本配额未通过完整解析，不能建立修改计划")
    drive = _volume_drive(str(entry["for_volume"]))
    current = int(entry["maximum_bytes"])
    used = int(entry["used_bytes"])
    allocated = int(entry["allocated_bytes"])
    desired = int(desired_maximum_bytes)
    if desired <= current:
        raise ValueError("本版本只允许增加卷影副本配额；缩减可能删除旧恢复快照")
    if desired < used or desired < allocated:
        raise ValueError("目标配额不能小于当前已用或已分配空间")
    if desired > 16 * 1024**4:
        raise ValueError("目标配额超过 16 TiB 安全上限")
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "supported": windows,
        "read_only": True,
        "execution_enabled": windows,
        "requires_administrator": True,
        "requires_explicit_confirmation": CONFIRM_TOKEN,
        "operation": "vssadmin resize shadowstorage /for=<volume> /on=<volume> /maxsize=<size>",
        "volume": drive,
        "storage_volume": str(entry["storage_volume"]),
        "current_maximum_bytes": current,
        "desired_maximum_bytes": desired,
        "used_bytes": used,
        "allocated_bytes": allocated,
        "increase_bytes": desired - current,
        "may_delete_snapshots": False,
        "windows_may_remove_shadow_copies": True,
        "reversible_by_tool": False,
        "reboot_required": False,
        "irreversible_warning": (
            "Windows 官方文档说明调整卷影副本存储关联大小可能导致已有卷影副本消失；"
            "本工具不主动删除快照，也不提供缩减配额回滚。执行前应在可恢复测试环境验证或做好独立备份。"
        ),
        "limitations": [
            "仅允许增加配额；不执行缩减或删除还原点/卷影副本。",
            "Windows 调整卷影副本存储关联大小可能导致已有卷影副本消失，影响不可在本工具内撤销。",
            "增加配额会占用更多磁盘空间，不会立即释放 C 盘空间。",
            "执行后必须重新读取 vssadmin list shadowstorage 核实实际配额。",
            "卷影副本配额不等于可立即使用的空间，快照增长取决于系统变化量。",
        ],
    }


def execute_vss_quota_increase(
    plan: dict,
    *,
    confirmation: str = "",
    runner=subprocess.run,
    admin_check=None,
    timeout: int = 90,
) -> dict:
    if plan.get("schema") != PLAN_SCHEMA or plan.get("supported") is not True:
        raise ValueError("卷影副本配额计划无效或平台不支持")
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if os.name != "nt":
        raise OSError("卷影副本配额管理仅支持 Windows")
    if admin_check is None:
        import ctypes
        try:
            admin_check = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin_check = lambda: False
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")
    drive = str(plan["volume"]).upper()
    desired = int(plan["desired_maximum_bytes"])
    before_state = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "volume": drive,
        "current_maximum_bytes": int(plan["current_maximum_bytes"]),
        "used_bytes": int(plan["used_bytes"]),
        "allocated_bytes": int(plan["allocated_bytes"]),
        "desired_maximum_bytes": desired,
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="VSS_QUOTA_INCREASE",
        phase="PREPARED",
        status="PENDING",
        before=before_state,
        details={
            "requires_confirmation": CONFIRM_TOKEN,
            "reversible_by_tool": False,
            "windows_may_remove_shadow_copies": True,
        },
    )
    # Use an exact byte count so the user's requested quota is not rounded by a display unit.
    size_arg = f"{desired}B"
    executable = shutil.which("vssadmin.exe") or "vssadmin.exe"
    argv = [executable, "resize", "shadowstorage",
            f"/for={drive}", f"/on={drive}", f"/maxsize={size_arg}"]
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        status = "SUCCEEDED_NEEDS_RESCAN" if cp.returncode == 0 else "FAILED"
        after_state = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "exit_code": int(cp.returncode),
            "stdout": (cp.stdout or "")[-3000:],
            "stderr": (cp.stderr or "")[-2000:],
            "verification_required": True,
        }
        journal_final = persist_system_change_record(
            operation="VSS_QUOTA_INCREASE",
            phase="COMPLETED" if cp.returncode == 0 else "NEEDS_REVIEW",
            status=status,
            before=before_state,
            after=after_state,
            details={
                "record_id": journal["record_id"],
                "requires_confirmation": CONFIRM_TOKEN,
                "reversible_by_tool": False,
                "windows_may_remove_shadow_copies": True,
            },
            record_id=journal["record_id"],
        )
        return {
            "schema": RESULT_SCHEMA,
            "status": status,
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-6000:],
            "stderr": (cp.stderr or "")[-3000:],
            "volume": drive,
            "desired_maximum_bytes": desired,
            "increase_bytes": int(plan["increase_bytes"]),
            "snapshots_deleted_by_tool": 0,
            "reboot_required": False,
            "verification_required": True,
            "notice": (
                "Windows 命令已完成，但尚未证明配额已按预期生效；请重新扫描并核实 vssadmin 实际结果。"
                "增加配额会占用更多磁盘空间，且 Windows 调整关联大小可能影响已有卷影副本，请核对快照清单。"
                if cp.returncode == 0 else
                "Windows 未接受配额修改；未报告成功。请重新读取当前配额后再决定是否重试。"
            ),
            "shell": False,
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="VSS_QUOTA_INCREASE",
            phase="INTERRUPTED",
            status="TIMEOUT",
            before=before_state,
            details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": RESULT_SCHEMA,
            "status": "TIMEOUT",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "journal_record_id": journal["record_id"],
            "error": repr(exc),
            "verification_required": True,
            "notice": "命令超时；先重新读取当前 VSS 配额与卷影副本清单，不要连续重复执行。",
        }
