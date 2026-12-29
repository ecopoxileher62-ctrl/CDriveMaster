from __future__ import annotations

from datetime import datetime, timezone


SCHEMA = "cdrivemaster.unified-execution-center.v2"

# Directory discovery is deliberately weaker evidence than a file-level preview.
# These weights rank what to inspect next; they never authorize a cleanup.
_CATEGORY_POINTS = {
    "browser_rebuildable_cache": 30,
    "regenerable_media_cache": 25,
    "developer_package_cache": 20,
}
_RISK_POINTS = {
    "LOW": 25, "低": 25,
    "MEDIUM": 15, "中": 15,
    "HIGH": 0, "高": 0,
    "CRITICAL": -20, "极高": -20,
}


def _priority(item: dict) -> tuple[int, str, str]:
    category = str(item.get("category") or "")
    risk = str(item.get("risk") or "未知")
    score = _CATEGORY_POINTS.get(category, 0) + _RISK_POINTS.get(risk.upper(), _RISK_POINTS.get(risk, -10))
    if item.get("discovery_path_reparse_checked") is True:
        score += 10
    if item.get("migration_candidate") is True:
        score += 5
    # Keep all directory-level findings in a review-only tier.
    tier = "优先预检" if score >= 40 else "常规预检" if score >= 20 else "谨慎复核"
    return score, tier, category


def build_execution_center_overview(
    discovery: dict | None,
    system_governance: dict | None = None,
) -> dict:
    """Build a ranked, read-only queue from existing discovery evidence."""
    discovery = discovery or {}
    candidates = discovery.get("candidates", []) or []
    protected = discovery.get("protected_categories", []) or []
    by_category: dict[str, dict] = {}
    rows = []
    for item in candidates:
        category = str(item.get("category") or "其他缓存")
        group = by_category.setdefault(category, {"count": 0, "applications": []})
        group["count"] += 1
        app = str(item.get("application") or "未知应用")
        if app not in group["applications"]:
            group["applications"].append(app)
        score, tier, _ = _priority(item)
        rows.append({
            "id": f"cache:{len(rows) + 1}",
            "title": app,
            "category": category,
            "path": str(item.get("path") or ""),
            "risk": str(item.get("risk") or "未知"),
            "priority_score": score,
            "priority_tier": tier,
            "status": "待文件级预检",
            "next_step": "先关闭对应应用，再枚举文件、检查占用/链接并跨盘备份校验；目录发现不代表可删除。",
            "candidate_size_bytes": None,
            "verified_reclaim_bytes": 0,
            "execution_authorized": False,
        })

    # Stable sort: priority, then risk and application name for reproducibility.
    rows.sort(key=lambda row: (
        -row["priority_score"],
        row["risk"].casefold(),
        row["title"].casefold(),
        row["path"].casefold(),
    ))

    system_items = (system_governance or {}).get("items", []) or []
    protected_ids = {"pagefile", "vss", "restore_points", "winre"}
    protected_system_count = sum(
        1 for item in system_items
        if item.get("estimate_type") == "PROTECTED_NOT_RECLAIMABLE"
        or item.get("id") in protected_ids
    )
    system_rows = [{
        "id": f"system:{item.get('id', index)}",
        "title": str(item.get("title") or "Windows 系统项目"),
        "category": "系统治理",
        "path": "",
        "risk": str(item.get("risk") or "未知"),
        "priority_score": 0,
        "priority_tier": "单独评估",
        "status": "保护 / 单独评估",
        "next_step": str(item.get("action") or "保持现状，先核实证据。"),
        "candidate_size_bytes": None,
        "verified_reclaim_bytes": 0,
        "execution_authorized": False,
    } for index, item in enumerate(system_items)]

    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "execution_authorized": False,
        "cache_candidate_count": len(candidates),
        "cache_category_count": len(by_category),
        "system_governance_count": len(system_rows),
        "protected_system_count": protected_system_count,
        "protected_scope_count": len(protected),
        "automatic_deletion_count": 0,
        "ranked_preview_count": len(rows),
        "categories": by_category,
        "protected_scope": list(protected),
        "items": rows + system_rows,
        "priority_method": {
            "category_points": dict(_CATEGORY_POINTS),
            "risk_points": dict(_RISK_POINTS),
            "reparse_checked_bonus": 10,
            "migration_candidate_bonus": 5,
            "meaning": "仅排序下一步人工预检顺序；不是可释放空间估算、风险豁免或清理授权。",
        },
        "notice": (
            "按已知缓存类别、风险标签和发现阶段的路径检查证据排序。当前输入是目录发现结果，"
            "尚未得到文件级候选和占用检查，因此不估算释放空间、不允许一键删除；"
            "系统治理项目单独展示，自动删除授权保持为 0。"
        ),
    }
