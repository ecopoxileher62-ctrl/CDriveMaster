from __future__ import annotations

from datetime import datetime, timezone


def _bytes(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def build_cache_opportunity_report(
    application_cache: dict | None,
    developer_cache: dict | None,
    *,
    limit: int = 30,
) -> dict:
    """Rank cache review opportunities without double-counting or authorizing execution."""
    rows = []
    app_report = application_cache or {}
    dev_report = developer_cache or {}

    for app in app_report.get("applications", []):
        size = _bytes(app.get("candidate_logical_bytes"))
        files = _bytes(app.get("candidate_files"))
        if not size and not files:
            continue
        process_state = str(app.get("process_state", "UNKNOWN"))
        if process_state == "NOT_DETECTED":
            readiness = "可进入二次预检"
            priority = "较高"
        elif process_state == "RUNNING":
            readiness = "应用运行中，暂不可处理"
            priority = "暂缓"
        else:
            readiness = "进程状态未知，暂不可处理"
            priority = "暂缓"
        rows.append({
            "kind": "browser_or_media_cache",
            "application": str(app.get("application", "未知应用")),
            "path": None,
            "files": files,
            "logical_bytes": size,
            "process_state": process_state,
            "priority": priority,
            "readiness": readiness,
            "recommended_method": "退出应用后重新扫描；使用应用专属缓存目录白名单和句柄复核。",
            "execution_authorized": False,
            "verified_reclaim_bytes": None,
            "evidence": "应用缓存专项报告的候选文件数与逻辑大小",
        })

    for item in dev_report.get("package_managers", []):
        measurement = item.get("measurement") or {}
        size = _bytes(measurement.get("logical_bytes"))
        files = _bytes(measurement.get("files"))
        if not size and not files:
            continue
        state = str(item.get("path_state", "未知"))
        if state == "可访问" and not _bytes(measurement.get("error_count")):
            readiness = "可进入官方命令预检"
            priority = "中"
        else:
            readiness = "路径或扫描状态异常，暂不可处理"
            priority = "暂缓"
        rows.append({
            "kind": "developer_package_cache",
            "application": str(item.get("application") or item.get("tool") or "开发工具缓存"),
            "path": item.get("path"),
            "files": files,
            "logical_bytes": size,
            "process_state": "NOT_CHECKED",
            "priority": priority,
            "readiness": readiness,
            "recommended_method": "确认包管理器任务停止后，仅调用该工具自身的官方缓存维护命令。",
            "execution_authorized": False,
            "verified_reclaim_bytes": None,
            "evidence": "包管理器报告的有效缓存路径与只读目录统计",
        })

    rows.sort(key=lambda row: (
        0 if row["priority"] == "较高" else 1 if row["priority"] == "中" else 2,
        -row["logical_bytes"],
        row["application"].casefold(),
    ))
    selected = rows[:max(0, min(int(limit), 200))]
    return {
        "schema": "cdrivemaster.cache-opportunity-report.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "items": selected,
        "item_count": len(selected),
        "browser_media_candidate_bytes": sum(
            x["logical_bytes"] for x in selected if x["kind"] == "browser_or_media_cache"
        ),
        "developer_cache_candidate_bytes": sum(
            x["logical_bytes"] for x in selected if x["kind"] == "developer_package_cache"
        ),
        "combined_candidate_bytes": None,
        "combined_total_note": (
            "不提供跨类别合计：不同报告的目录范围可能重叠，且逻辑大小不是实际可回收空间。"
        ),
        "execution_authorized": False,
        "verified_reclaim_bytes": None,
        "notice": (
            "这是缓存专项复核队列，不是清理许可。进程未检测到不等于文件未被占用；"
            "开发工具缓存必须使用各包管理器官方命令；任何项目均需重新预检和用户确认。"
        ),
    }
