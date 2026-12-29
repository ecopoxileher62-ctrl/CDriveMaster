from __future__ import annotations
import os, uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Callable
from .staging import _tree_manifest, _is_reparse

def build_activation_plan(copy_result: dict) -> dict:
    if copy_result.get('status') != 'STAGED_AND_VERIFIED':
        raise ValueError('只有完整校验通过的暂存副本才允许生成切换计划')
    source = Path(copy_result['source']).resolve(strict=True)
    target = Path(copy_result['staging_directory']).resolve(strict=True)
    if not source.is_dir() or not target.is_dir() or _is_reparse(source) or _is_reparse(target):
        raise ValueError('源目录或目标目录状态异常')
    sm, sb, ss = _tree_manifest(source)
    tm, tb, ts = _tree_manifest(target)
    if sb or tb or sm != tm or ss != ts:
        raise RuntimeError('源目录与暂存目录清单不一致')
    backup = source.with_name(f'{source.name}.CDM-Original-{uuid.uuid4().hex[:8]}')
    return {'schema':'cdrivemaster.activation-plan.v1','created_at':datetime.now(timezone.utc).isoformat(),
            'source':str(source),'target':str(target),'backup':str(backup),'file_count':len(sm),
            'total_bytes':ss,'activation_enabled':False,
            'notice':'仅预检。当前没有真实 Windows Junction provider，不会切换路径。'}


def activate_with_provider(
    plan: dict,
    junction_creator: Callable[[Path, Path], None],
    process_check: Callable[[str], dict] | None = None,
    application_health_check: Callable[[Path, Path], dict] | None = None,
    confirm: bool = False,
) -> dict:
    """
    Controlled activation transaction.

    Both a system-level process check and an application-specific health check
    are mandatory. This API is not exposed in the GUI until Windows 10/11
    end-to-end fault-injection tests have passed.
    """
    if not confirm:
        raise PermissionError("路径切换必须由用户明确确认")
    if process_check is None:
        raise RuntimeError("缺少 Restart Manager 检查，拒绝切换")
    if application_health_check is None:
        raise RuntimeError("缺少应用启动/读写健康检查，拒绝切换")
    if plan.get("schema") != "cdrivemaster.activation-plan.v1":
        raise ValueError("不支持的切换计划")
    if os.name != "nt":
        raise OSError("路径切换仅支持 Windows")

    source, target, backup = Path(plan["source"]), Path(plan["target"]), Path(plan["backup"])
    if not source.is_dir() or not target.is_dir() or backup.exists():
        raise FileNotFoundError("源/目标目录不存在或备份路径已占用")

    process_state = process_check(str(source))
    if not isinstance(process_state, dict) or not process_state.get("safe_to_switch"):
        raise RuntimeError("Restart Manager 检查为占用或未知，拒绝切换")

    sm, sb, ss = _tree_manifest(source)
    tm, tb, ts = _tree_manifest(target)
    if sb or tb or sm != tm or ss != ts:
        raise RuntimeError("切换前再次校验失败")

    # Recheck immediately before the rename to reduce the race window.
    process_state = process_check(str(source))
    if not isinstance(process_state, dict) or not process_state.get("safe_to_switch"):
        raise RuntimeError("切换前二次占用检查失败，拒绝切换")

    os.replace(source, backup)
    try:
        junction_creator(source, target)
        if not source.is_dir() or not _is_reparse(source):
            raise RuntimeError("创建器未创建目录重解析点")

        health = application_health_check(source, target)
        if not isinstance(health, dict) or not health.get("healthy"):
            raise RuntimeError(f"应用健康检查失败：{health!r}")

        return {
            "status": "ACTIVATED_BACKUP_RETAINED",
            "source_link": str(source), "target": str(target),
            "original_backup": str(backup), "rollback_available": True,
            "process_check": process_state, "application_health": health,
            "original_backup_retained": True,
        }
    except Exception as exc:
        try:
            if source.is_symlink() or (source.exists() and _is_reparse(source)):
                source.rmdir()
            os.replace(backup, source)
            rollback = "RESTORED"
        except Exception as rollback_exc:
            rollback = f"ROLLBACK_FAILED: {rollback_exc!r}"
        return {
            "status": "ACTIVATION_FAILED", "error": repr(exc),
            "rollback": rollback, "backup": str(backup),
            "source_restored": rollback == "RESTORED",
        }

def rollback_activation(plan: dict, confirm: bool=False) -> dict:
    if not confirm: raise PermissionError('回滚必须明确确认')
    source,backup=Path(plan['source']),Path(plan['backup'])
    if not backup.is_dir(): raise FileNotFoundError(backup)
    if not source.exists() or not _is_reparse(source): raise RuntimeError('原路径不是预期目录联接，拒绝处理')
    source.rmdir(); os.replace(backup,source)
    return {'status':'ROLLED_BACK','restored_source':str(source)}
