"""Read-only inspection of Windows system restore points.

The tool never deletes restore points: Windows exposes no supported API for
removing them, and third-party deletion tools are a well known source of
unrecoverable states.  This module only lists what Windows reports, reports
whether system protection is enabled, and returns a retention recommendation
that the user can apply through the official System Protection dialog.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone

SCHEMA = "cdrivemaster.restore-point-inventory.v1"
RECOMMENDED_KEEP = 3


def _powershell() -> str:
    return shutil.which("powershell.exe") or "powershell.exe"


def list_restore_points(
    *,
    runner=subprocess.run,
    is_windows: bool | None = None,
    timeout: int = 60,
) -> dict:
    """List existing restore points without changing anything."""
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    if not windows:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": False,
            "protection_enabled": None,
            "restore_points": [],
            "count": 0,
            "notice": "仅支持 Windows；未读取任何还原点信息。",
        }

    script = (
        "$ErrorActionPreference='Stop'; "
        "$cfg=Get-CimInstance -Namespace root/default -ClassName SystemRestoreConfig -ErrorAction SilentlyContinue; "
        "$enabled=$null;$rpStatus=$null;if($null -ne $cfg){$rpStatus=[int]$cfg.RPStatus;$enabled=($rpStatus -eq 1)}; "
        "$points=@(Get-ComputerRestorePoint -ErrorAction SilentlyContinue | "
        "Sort-Object SequenceNumber -Descending | "
        "Select-Object SequenceNumber,Description,CreationTime,RestorePointType); "
        "[pscustomobject]@{ProtectionEnabled=$enabled;ProtectionStatus=$rpStatus;"
        "RestorePoints=$points}|ConvertTo-Json -Depth 5 -Compress"
    )
    try:
        proc = runner(
            [_powershell(), "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": True,
            "protection_enabled": None,
            "restore_points": [],
            "count": 0,
            "status": "TIMEOUT",
            "notice": "读取还原点列表超时；请在系统保护界面人工确认。",
        }
    except OSError as exc:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": True,
            "protection_enabled": None,
            "restore_points": [],
            "count": 0,
            "status": "FAILED",
            "error": repr(exc),
            "notice": "无法调用 PowerShell 读取还原点。",
        }

    stdout = (proc.stdout or "").strip()
    if proc.returncode != 0:
        message = (proc.stderr or stdout or "").strip()
        protection_disabled = "system protection is disabled" in message.lower() or \
            "系统保护" in message
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": True,
            "protection_enabled": False if protection_disabled else None,
            "system_protection_disabled": protection_disabled,
            "restore_points": [],
            "count": 0,
            "status": "FAILED",
            "exit_code": int(proc.returncode),
            "error": message[-1200:],
            "notice": (
                "系统保护当前不可用，未能读取还原点；本工具不会擅自开启系统保护。"
                if protection_disabled else
                "读取还原点失败；请在系统保护界面人工确认，本工具不会修改系统保护配置。"
            ),
        }

    rows: list[dict] = []
    protection_enabled = None
    if stdout:
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and "RestorePoints" in payload:
            protection_enabled = payload.get("ProtectionEnabled")
            payload = payload.get("RestorePoints") or []
        if isinstance(payload, dict):
            payload = [payload]
        if isinstance(payload, list):
            for item in payload:
                if not isinstance(item, dict):
                    continue
                rows.append({
                    "sequence_number": item.get("SequenceNumber") or item.get("sequenceNumber"),
                    "description": item.get("Description") or item.get("description") or "",
                    "created_at": item.get("CreationTime") or item.get("creationTime"),
                    "type": item.get("RestorePointType") or item.get("restorePointType"),
                })

    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "supported": True,
        "status": "OK",
        "protection_enabled": protection_enabled if isinstance(protection_enabled, bool) else None,
        "protection_status": "ENABLED" if protection_enabled is True else "DISABLED" if protection_enabled is False else "UNKNOWN",
        "system_protection_disabled": False,
        "restore_points": rows,
        "count": len(rows),
        "retention_policy": {
            "keep_recent": RECOMMENDED_KEEP,
            "current": len(rows),
            "action": (
                "系统保护未启用；先在系统保护设置中评估并启用，再创建新的还原点。不要为了释放空间清理现有还原点。"
                if protection_enabled is False else
                "系统保护状态未知；请先在系统保护界面核实，不要据此清理还原点。"
                if protection_enabled is not True else
                "建议在系统保护界面保留最近 %d 个还原点" % RECOMMENDED_KEEP
                if len(rows) > RECOMMENDED_KEEP else
                "系统保护已启用；当前还原点数量在建议范围内，无需清理"
            ),
            "how": "控制面板 → 系统 → 系统保护 → 配置 → 删除（仅由用户在官方界面执行）",
        },
        "deletion_supported_by_tool": False,
        "notice": (
            "本工具只读取还原点，不删除任何还原点；Windows 未提供受支持的删除接口，"
            "第三方删除方式可能导致系统无法恢复。还原点不是个人文件备份。"
        ),
    }
