from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


BATCH_PLAN_SCHEMA = "cdrivemaster.cache-cleanup-batch-plan.v1"
BATCH_RESULT_SCHEMA = "cdrivemaster.cache-cleanup-batch-result.v1"
SUCCESS_STATUSES = {"SUCCEEDED", "SUCCESS", "COMPLETED", "CACHE_EVACUATED_BACKUP_RETAINED"}


def _canonical_source(plan: dict) -> str:
    raw = plan.get("source")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("清理计划缺少源目录")
    source = Path(raw).resolve(strict=True)
    if not source.is_dir():
        raise ValueError("源目录不存在")
    return str(source).casefold()


def _capacity(plans: list[dict], backup_parent: str) -> tuple[int, int]:
    parent = Path(backup_parent).resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("备份目标目录无效")
    sources, destinations, volumes = [], set(), set()
    total, margin = 0, 0
    for plan in plans:
        if (plan.get("schema") != "cdrivemaster.cache-cleanup-plan.v1"
                or plan.get("capacity_ok") is not True or plan.get("rejected")):
            raise ValueError("单项计划无效或预检未通过")
        source = Path(_canonical_source(plan))
        if any(source == old or source in old.parents or old in source.parents for old in sources):
            raise ValueError("源目录重复或相互包含")
        sources.append(source)
        if Path(plan["backup_parent"]).resolve(strict=True) != parent:
            raise ValueError("备份目标与批量计划不一致")
        destination = Path(plan["backup_directory"])
        if (not destination.is_absolute() or ".." in destination.parts
                or destination.parent.resolve(strict=True) != parent
                or destination.exists() or destination.is_symlink()
                or str(destination).casefold() in destinations):
            raise ValueError("备份目录异常或重复")
        destinations.add(str(destination).casefold())
        volume = plan.get("backup_volume")
        if volume is None or plan.get("source_volume") is None or volume == plan["source_volume"]:
            raise ValueError("备份卷身份异常")
        volumes.add(volume)
        size, required = plan.get("total_bytes"), plan.get("required_backup_free_bytes")
        if type(size) is not int or type(required) is not int or not 0 <= size <= required:
            raise ValueError("备份容量数据异常")
        total += size
        margin = max(margin, required - size)
    if len(volumes) != 1:
        raise ValueError("批量备份卷身份不一致")
    return total + margin, int(shutil.disk_usage(parent).free)


def build_cache_cleanup_batch_plan(
    candidates: list[dict],
    backup_parent: str,
    *,
    plan_builder: Callable[[dict, str], dict],
) -> dict:
    """
    Preflight every selected cache candidate before any mutation.
    A single unsafe/incomplete item blocks the entire batch.
    """
    if not candidates:
        raise ValueError("至少选择一个缓存项目")
    plans = []
    seen = set()
    errors = []
    for index, candidate in enumerate(candidates, start=1):
        try:
            plan = plan_builder(candidate, backup_parent)
            source = _canonical_source(plan)
            if source in seen:
                errors.append({"index": index, "source": source, "reason": "重复源目录"})
                continue
            seen.add(source)
            plans.append(plan)
            if not plan.get("capacity_ok") or plan.get("rejected"):
                errors.append({
                    "index": index,
                    "source": source,
                    "reason": "单项预检未通过或存在拒绝项",
                    "rejected_count": len(plan.get("rejected") or []),
                    "capacity_ok": bool(plan.get("capacity_ok")),
                })
        except Exception as exc:
            errors.append({"index": index, "reason": repr(exc)})

    required = free = None
    if len(plans) == len(candidates) and not errors:
        try:
            required, free = _capacity(plans, backup_parent)
            if free < required:
                errors.append({"reason": "备份盘不足以容纳全部项目及安全余量"})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append({"reason": str(exc)})
    ready = len(plans) == len(candidates) and not errors
    return {
        "schema": BATCH_PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "item_count": len(candidates),
        "ready": ready,
        "plans": plans,
        "backup_parent": str(backup_parent),
        "required_backup_free_bytes": required,
        "backup_free_bytes": free,
        "errors": errors,
        "total_files": sum(int(p.get("file_count", 0)) for p in plans),
        "total_bytes": sum(int(p.get("total_bytes", 0)) for p in plans),
        "execution_authorized": False,
        "execution_performed": False,
        "notice": (
            "批量任务先完成所有项目预检；任一项目不通过则整批阻断。"
            "执行仍需用户二次确认，按单项事务顺序处理；每项备份保留并单独校验。"
        ),
    }


def execute_cache_cleanup_batch(
    batch_plan: dict,
    *,
    confirm: bool = False,
    executor: Callable[[dict, bool], dict],
) -> dict:
    if confirm is not True:
        raise PermissionError("批量清理必须经过明确确认")
    if batch_plan.get("schema") != BATCH_PLAN_SCHEMA or batch_plan.get("ready") is not True:
        raise ValueError("批量预检未通过，拒绝执行")
    plans = batch_plan.get("plans")
    if not isinstance(plans, list) or len(plans) != int(batch_plan.get("item_count", -1)) or not plans:
        raise ValueError("批量计划项目数量异常，拒绝执行")

    required, free = _capacity(plans, batch_plan["backup_parent"])
    if free < required:
        raise RuntimeError("备份盘剩余空间不足以容纳整批，未开始清理")

    results = []
    stopped = False
    for index, plan in enumerate(plans, start=1):
        try:
            result = executor(plan, True)
            if not isinstance(result, dict):
                raise TypeError("单项执行未返回结构化结果")
            results.append({"index": index, "source": plan.get("source"), "result": result})
            status = str(result.get("status", "")).upper()
            if status not in SUCCESS_STATUSES:
                stopped = True
                break
        except Exception as exc:
            results.append({"index": index, "source": plan.get("source"), "error": repr(exc)})
            stopped = True
            break

    succeeded = sum(
        1 for row in results
        if isinstance(row.get("result"), dict)
        and str(row["result"].get("status", "")).upper() in SUCCESS_STATUSES
    )
    return {
        "schema": BATCH_RESULT_SCHEMA,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "status": "SUCCEEDED" if not stopped and succeeded == len(plans) else
                  "PARTIAL_STOPPED" if succeeded else "FAILED",
        "planned_count": len(plans),
        "processed_count": len(results),
        "succeeded_count": succeeded,
        "remaining_count": len(plans) - len(results),
        "stopped_after_failure": stopped,
        "results": results,
        "execution_authorized": True,
        "execution_performed": bool(results),
        "notice": "批量任务逐项执行；遇到首个失败/部分成功即停止后续项目。已完成项目的备份保留，不自动回滚或删除备份。",
    }
