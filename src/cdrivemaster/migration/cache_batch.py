from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


BATCH_PLAN_SCHEMA = "cdrivemaster.cache-cleanup-batch-plan.v1"
BATCH_RESULT_SCHEMA = "cdrivemaster.cache-cleanup-batch-result.v1"


def _canonical_source(plan: dict) -> str:
    source = Path(str(plan.get("source", "")))
    if not str(source):
        raise ValueError("清理计划缺少源目录")
    return str(source.resolve(strict=True)).casefold()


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

    ready = len(plans) == len(candidates) and not errors
    return {
        "schema": BATCH_PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "item_count": len(candidates),
        "ready": ready,
        "plans": plans,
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

    results = []
    stopped = False
    for index, plan in enumerate(plans, start=1):
        try:
            result = executor(plan, True)
            results.append({"index": index, "source": plan.get("source"), "result": result})
            status = str(result.get("status", "")).upper()
            if status not in {"SUCCEEDED", "SUCCESS", "COMPLETED"}:
                stopped = True
                break
        except Exception as exc:
            results.append({"index": index, "source": plan.get("source"), "error": repr(exc)})
            stopped = True
            break

    succeeded = sum(
        1 for row in results
        if isinstance(row.get("result"), dict)
        and str(row["result"].get("status", "")).upper() in {"SUCCEEDED", "SUCCESS", "COMPLETED"}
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
