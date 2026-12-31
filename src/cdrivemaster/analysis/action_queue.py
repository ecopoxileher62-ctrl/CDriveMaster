from __future__ import annotations


def _risk_rank(value: str) -> int:
    return {"低": 0, "中": 1, "高": 2}.get(str(value), 3)


def build_action_queue(opportunities: dict, limit: int = 20) -> dict:
    """
    Convert opportunity recommendations into a practical review queue.

    This is prioritization only. It never grants execution permission and never
    treats logical size / upper bounds as verified reclaim.
    """
    source_rows = opportunities.get("top_opportunities") or []
    rows = []
    for original in source_rows:
        row = dict(original)
        risk = str(row.get("risk", "未知"))
        confidence = str(row.get("confidence", "未知"))
        title = str(row.get("title", "未命名建议"))
        source = str(row.get("source", ""))
        action = str(row.get("action", "先查看证据，再决定是否处理。"))

        if title.startswith("临时文件复核") or "临时文件" in title:
            group = "临时文件复核"
            next_step = "打开临时文件专项，按保留期限及占用状态复核。"
        elif title.startswith("复核缓存文件"):
            group = "缓存复核"
            next_step = "打开应用缓存专项，确认应用已退出并检查具体缓存目录。"
        elif "休眠文件" in title:
            group = "系统功能取舍"
            next_step = "先确认是否需要休眠/快速启动；不要仅按文件大小决定关闭。"
        elif "Windows 组件存储" in title or "WinSxS" in title:
            group = "Windows 官方维护"
            next_step = "使用 Windows 官方 DISM 维护流程；禁止手动删除组件文件。"
        elif "重复" in title:
            group = "重复文件复核"
            next_step = "逐组核对版本、来源和使用情况；当前只提供查重，不自动删除。"
        elif "临时" in title or "Temp" in title:
            group = "临时文件复核"
            next_step = "确认文件不被应用使用，并按清理中心的窄范围规则复核。"
        else:
            group = "人工评估"
            next_step = "先检查路径、文件用途和备份情况；不明确时保持不动。"

        # Use the existing opportunity score only as a tie-breaker after risk.
        try:
            score = float(row.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        try:
            upper = max(0, int(row.get("bytes_upper_bound") or 0))
        except (TypeError, ValueError):
            upper = 0

        rows.append({
            "title": title,
            "group": group,
            "risk": risk,
            "risk_rank": _risk_rank(risk),
            "confidence": confidence,
            "score": score,
            "bytes_upper_bound": upper,
            "source": source,
            "evidence": str(row.get("evidence", "")),
            "action": action,
            "next_step": next_step,
            "requires_user_review": True,
            "execution_authorized": False,
            "verified_reclaim_bytes": 0,
            "warning": str(row.get("warning", "")),
        })

    # Safer / more evidenced recommendations first. Potential size is only a
    # tie-breaker, never allowed to move high/unknown-risk actions above low-risk.
    rows.sort(key=lambda x: (
        x["risk_rank"],
        0 if x["confidence"] in {"高", "high", "HIGH"} else
        1 if x["confidence"] in {"中", "medium", "MEDIUM"} else 2,
        -x["score"],
        -x["bytes_upper_bound"],
        x["title"].casefold(),
    ))
    selected = rows[:max(0, int(limit))]
    return {
        "schema": "cdrivemaster.action-queue.v1",
        "items": selected,
        "item_count": len(selected),
        "source_opportunity_count": len(source_rows),
        "execution_authorized": False,
        "verified_reclaim_bytes": 0,
        "notice": "优先级队列仅用于安排人工复核；不代表清理许可、确定收益或自动执行顺序。",
    }
