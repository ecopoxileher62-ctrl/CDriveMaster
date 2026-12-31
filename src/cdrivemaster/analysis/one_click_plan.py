from __future__ import annotations

from datetime import datetime, timezone

from .system_governance import build_system_governance_advice


PLAN_SCHEMA = "cdrivemaster.one-click-slimming-plan.v1"


def _classify(row: dict) -> tuple[str, str, str]:
    title = str(row.get("title", ""))
    group = str(row.get("group", ""))
    if group != "临时文件复核" and ("缓存" in title or group == "缓存复核"):
        return (
            "CACHE_REVIEW",
            "应用缓存专项预览",
            "需要重新枚举精确缓存目录、确认应用已退出，并检查链接/占用对象；当前建议队列不构成删除授权。",
        )
    if "临时" in title or "Temp" in title or group == "临时文件复核":
        return (
            "TEMP_REVIEW",
            "临时文件专项预览",
            "需要确认属于标准临时目录、满足保留期限、执行前元数据未变化；不得扩大到整个 Temp 目录。",
        )
    if "休眠" in title:
        return (
            "SYSTEM_DECISION",
            "系统功能影响评估",
            "关闭休眠会改变 Windows 功能；必须由用户明确决定是否放弃休眠/快速启动，并使用系统官方命令。",
        )
    if "组件存储" in title or "WinSxS" in title:
        return (
            "WINDOWS_MAINTENANCE",
            "DISM 官方分析",
            "只能先运行 Windows 官方组件存储分析；禁止手动删除 WinSxS 内容，收益需由系统工具报告。",
        )
    if "重复" in title:
        return (
            "DUPLICATE_REVIEW",
            "重复文件保留方案",
            "需要逐组确认保留副本、路径和备份；相同哈希不代表可直接删除，当前无自动删除授权。",
        )
    if "大型文件" in title or "大文件" in title:
        return (
            "LARGE_FILE_REVIEW",
            "大文件用途确认",
            "需要用户确认文件用途和备份；可先跨盘复制并校验，但复制本身不会释放 C 盘空间。",
        )
    return (
        "MANUAL_REVIEW",
        "人工用途核实",
        "当前无法证明该项目可安全清理；必须核实用途和备份，未确认前保持原状。",
    )


def build_one_click_slimming_plan(report: dict, *, generated_at: str | None = None) -> dict:
    """
    Turn scan recommendations into a staged, non-executable slimming plan.
    Potential byte values are intentionally never summed because source scopes
    can overlap and no candidate is a verified reclaim result.
    """
    queue_report = report.get("action_queue") or {}
    source_rows = queue_report.get("items") or []
    items = []
    for index, row in enumerate(source_rows, start=1):
        category, next_action, blocker = _classify(row)
        try:
            upper = max(0, int(row.get("bytes_upper_bound") or 0))
        except (TypeError, ValueError):
            upper = 0
        risk = str(row.get("risk", "未知"))
        confidence = str(row.get("confidence", "未知"))
        items.append({
            "sequence": index,
            "title": str(row.get("title", "未命名项目")),
            "category": category,
            "category_label": next_action,
            "source": str(row.get("source", "")),
            "risk": risk,
            "confidence": confidence,
            "candidate_upper_bound_bytes": upper if upper else None,
            "candidate_size_is_additive": False,
            "verified_reclaim_bytes": 0,
            "next_action": next_action,
            "blocker": blocker,
            "requires_user_review": True,
            "execution_authorized": False,
            "evidence": str(row.get("evidence", "")),
            "warning": str(row.get("warning", "")),
        })

    counts: dict[str, int] = {}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    # System-level recommendations are integrated as a separate, protected
    # section. They are deliberately not mixed into file-cleanup candidates:
    # pagefile/VSS/restore points/WinRE are not reclaimable cleanup items.
    system_report = report.get("system_storage") or {}
    system_advice = build_system_governance_advice(system_report)
    system_items = []
    for row in system_advice.get("items", []):
        system_items.append({
            "id": row.get("id"),
            "title": row.get("title", "系统治理项目"),
            "evidence": row.get("evidence", ""),
            "risk": row.get("risk", "未知"),
            "priority": row.get("priority", 0),
            "space_estimate_bytes": row.get("space_estimate_bytes"),
            "estimate_type": row.get("estimate_type", "UNKNOWN"),
            "action": row.get("action", "保持现状并进一步核验。"),
            "requires_user_confirmation": bool(row.get("requires_confirmation")),
            "execution_authorized": False,
            "automatically_executable": False,
            "protected_from_one_click_cleanup": row.get("id") in {
                "pagefile", "vss", "restore_points", "winre"
            },
        })

    protected_count = sum(1 for x in system_items if x["protected_from_one_click_cleanup"])
    return {
        "schema": PLAN_SCHEMA,
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
        "source": "C Drive Master read-only analysis/action queue",
        "plan_status": "REVIEW_REQUIRED" if items else "NO_CANDIDATES",
        "item_count": len(items),
        "category_counts": counts,
        "items": items,
        "system_governance": {
            "schema": system_advice.get("schema"),
            "item_count": len(system_items),
            "items": system_items,
            "protected_item_count": protected_count,
            "candidate_upper_bound_bytes": system_advice.get("candidate_upper_bound_bytes", 0),
            "guaranteed_reclaimable_bytes": system_advice.get("guaranteed_reclaimable_bytes", 0),
            "automatically_executable_count": 0,
            "notice": system_advice.get("notice", ""),
        },
        "candidate_upper_bounds_are_non_additive": True,
        "candidate_upper_bound_sum_bytes": None,
        "verified_reclaim_bytes": 0,
        "execution_authorized": False,
        "execution_performed": False,
        "next_stage": (
            "先处理低风险文件候选的专项预览；系统治理项目单独展示，不混入可释放空间，也不授予自动执行权限。"
            if items else "请先完成一次 C 盘全面扫描；系统治理项目仅作保护性提示，不代表已有可清理候选。"
        ),
        "notice": (
            "本计划用于将建议收敛为可操作的分阶段清单，不是自动删除命令。"
            "候选逻辑大小可能重叠，故不求和；实际净释放量必须由每次操作前后卷空闲空间差值确认。"
        ),
    }
