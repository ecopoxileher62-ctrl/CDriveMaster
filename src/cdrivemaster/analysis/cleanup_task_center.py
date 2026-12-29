"""Unified, non-executable cleanup task center with overlap protection."""
from __future__ import annotations

from datetime import datetime, timezone
import ntpath

TASK_CENTER_SCHEMA = "cdrivemaster.cleanup-task-center.v1"


def _canonical_path(value: object) -> str:
    raw = str(value or "").strip().strip('"')
    if not raw:
        return ""
    return ntpath.normcase(ntpath.normpath(raw))


def _is_same_or_nested(left: str, right: str) -> bool:
    if not left or not right:
        return False
    try:
        common = ntpath.commonpath([left, right])
    except ValueError:
        return False
    return common == left or common == right


def _event_matches(task: dict, event: dict) -> bool:
    action = str(event.get("action") or "").casefold()
    source = _canonical_path(event.get("source"))
    title = str(task.get("title") or "").casefold()
    task_source = _canonical_path(task.get("source"))
    return bool(
        (source and task_source and source == task_source)
        or (action and title and (action in title or title in action))
    )


def build_cleanup_task_center(
    plan: dict,
    history_events: list[dict] | None = None,
    *,
    generated_at: str | None = None,
) -> dict:
    """Build an auditable task queue; never grants execution authorization."""
    plan = plan or {}
    rows = plan.get("items") or []
    events = history_events or []
    tasks = []
    for index, row in enumerate(rows, start=1):
        source = str(row.get("source") or "")
        path = _canonical_path(source)
        blockers = []
        if row.get("execution_authorized") is not True:
            blockers.append("尚未取得专项预览与用户确认；此任务中心不授予执行权限。")
        if row.get("requires_user_review", True):
            blockers.append("需要用户核对文件用途、范围及备份。")
        if str(row.get("risk", "未知")).casefold() in {"high", "高", "critical", "严重", "未知", "unknown"}:
            blockers.append("风险较高或未知，不进入批量自动执行。")
        tasks.append({
            "task_id": f"cleanup-{index:03d}",
            "sequence": index,
            "title": str(row.get("title") or "未命名清理项目"),
            "category": str(row.get("category") or "MANUAL_REVIEW"),
            "source": source,
            "canonical_scope": path or None,
            "risk": row.get("risk", "未知"),
            "candidate_upper_bound_bytes": row.get("candidate_upper_bound_bytes"),
            "scope_conflict_with": [],
            "task_status": "WAITING_REVIEW",
            "blockers": blockers,
            "execution_authorized": False,
            "execution_performed": False,
            "matched_history_event_ids": [],
        })

    # Any same/nested source scopes are flagged, not added together or batch-run.
    for i, task in enumerate(tasks):
        left = task["canonical_scope"]
        if not left:
            continue
        for other in tasks[i + 1:]:
            right = other["canonical_scope"]
            if right and _is_same_or_nested(left, right):
                task["scope_conflict_with"].append(other["task_id"])
                other["scope_conflict_with"].append(task["task_id"])

    for task in tasks:
        if task["scope_conflict_with"]:
            task["task_status"] = "BLOCKED_OVERLAPPING_SCOPE"
            task["blockers"].append(
                "检测到与其他候选路径相同或包含关系；必须拆分范围并重新专项预览，禁止重复计算或批量处理。"
            )

    # History is evidence only. Matching a past event does not mean this task is complete.
    for task in tasks:
        for event in events:
            if _event_matches(task, event) and event.get("event_id"):
                task["matched_history_event_ids"].append(str(event["event_id"]))

    counts = {}
    for task in tasks:
        counts[task["task_status"]] = counts.get(task["task_status"], 0) + 1

    conflict_count = sum(bool(task["scope_conflict_with"]) for task in tasks)
    return {
        "schema": TASK_CENTER_SCHEMA,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
        "task_count": len(tasks),
        "status_counts": counts,
        "overlapping_scope_task_count": conflict_count,
        "waiting_review_count": counts.get("WAITING_REVIEW", 0),
        "blocked_count": sum(
            1 for task in tasks if task["task_status"].startswith("BLOCKED")
        ),
        "completed_count": 0,
        "progress_percent": 0 if tasks else 100,
        "candidate_upper_bound_sum_bytes": None,
        "candidate_sizes_additive": False,
        "tasks": tasks,
        "execution_authorized": False,
        "execution_performed": False,
        "notice": (
            "统一任务中心只负责排序、范围冲突识别和历史证据关联；不执行清理。"
            "候选空间上限不相加；历史记录匹配不自动代表当前任务已完成。"
        ),
    }
