from __future__ import annotations


def build_dashboard_summary(report: dict) -> dict:
    """Conservative dashboard summary; candidate logical bytes are not reclaim guarantees."""
    cleanup = report.get("cleanup_preview") or {}
    opportunities = report.get("opportunities") or {}
    totals = opportunities.get("totals") or {}
    rows = opportunities.get("top_opportunities") or []

    risk_counts = {"低": 0, "中": 0, "高": 0, "未知": 0}
    groups = {"缓存候选": 0, "系统维护": 0, "人工评估": 0}
    for row in rows:
        risk = str(row.get("risk", "未知"))
        risk_counts[risk if risk in risk_counts else "未知"] += 1
        title = str(row.get("title", ""))
        if title.startswith(("复核缓存文件", "临时文件复核")):
            groups["缓存候选"] += 1
        elif "Windows 组件存储" in title or "休眠文件" in title:
            groups["系统维护"] += 1
        else:
            groups["人工评估"] += 1

    return {
        "cache_candidate_count": int(cleanup.get("candidate_count", 0) or 0),
        "candidate_logical_bytes": int(cleanup.get(
            "candidate_bytes", totals.get("candidate_logical_bytes", 0)
        ) or 0),
        "opportunity_count": int(opportunities.get("opportunity_count", len(rows)) or 0),
        "unknown_savings_items": int(totals.get("unknown_savings_items", 0) or 0),
        "risk_counts_in_top_list": risk_counts,
        "visible_action_groups": groups,
        "verified_reclaim_bytes": 0,
        "execution_performed": False,
        "notice": (
            "候选逻辑大小不是实际可释放量；不同分析来源可能重叠。"
            "本次全面分析只读，已验证净释放量为 0；必须完成具体清理事务后才能记录实际释放。"
        ),
    }
