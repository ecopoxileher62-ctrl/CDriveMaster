from __future__ import annotations

import ntpath
import os
from datetime import datetime, timezone


def _path_key(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    # Windows paths are case-insensitive even when this report is generated on
    # another platform (e.g. in CI or while inspecting an exported report).
    return ntpath.normcase(ntpath.normpath(raw)).casefold()


def _risk_rank(value: str) -> int:
    return {
        "低": 0, "中": 1, "高": 2, "极高": 3,
        "未知": 4, "暂缓": 5,
    }.get(str(value), 4)


def _size(value) -> int:
    try:
        if isinstance(value, bool):
            return 0
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def build_unified_review_report(
    cleanup_preview: dict | None,
    large_file_review: dict | None,
    action_queue: dict | None,
    *,
    limit: int = 50,
) -> dict:
    """
    Merge exact-file cache candidates, large-file reviews and ranked actions.
    Exact paths are deduplicated. Directory/category aggregates are deliberately
    excluded from the byte total because they may overlap with file-level rows.
    This is a read-only human-review queue, never an execution plan.
    """
    by_path: dict[str, dict] = {}
    non_path_actions: list[dict] = []
    duplicate_count = 0

    for row in (cleanup_preview or {}).get("candidates", []) or []:
        path = str(row.get("path", "") or "")
        key = _path_key(path)
        if not key:
            continue
        size = _size(row.get("size_bytes"))
        item = {
            "path": path,
            "title": str(row.get("category") or "缓存候选文件"),
            "source": "cache_candidate",
            "size_bytes": size,
            "risk": str(row.get("risk") or "中"),
            "group": "缓存候选",
            "evidence": str(row.get("reason") or row.get("rule_id") or "缓存规则命中"),
            "recommended_action": "退出对应应用后重新扫描；执行前必须通过句柄检查、跨盘备份和哈希校验。",
            "execution_authorized": False,
        }
        if key in by_path:
            duplicate_count += 1
            if size > by_path[key]["size_bytes"]:
                by_path[key]["size_bytes"] = size
            # Prefer the more restrictive risk classification.
            if _risk_rank(item["risk"]) > _risk_rank(by_path[key]["risk"]):
                by_path[key]["risk"] = item["risk"]
            by_path[key]["source"] = "duplicate_evidence"
        else:
            by_path[key] = item

    for row in (large_file_review or {}).get("files", []) or []:
        path = str(row.get("path", "") or "")
        key = _path_key(path)
        if not key:
            continue
        item = {
            "path": path,
            "title": str(row.get("name") or "大型文件"),
            "source": "large_file_review",
            "size_bytes": _size(row.get("size_bytes")),
            "risk": str(row.get("risk") or "未知"),
            "group": str(row.get("group") or "大型文件人工审查"),
            "evidence": "扫描器最大文件清单；文件大小不能证明文件无用。",
            "recommended_action": str(row.get("action") or "人工核实用途、所有者和备份；不得自动删除或迁移。"),
            "execution_authorized": False,
        }
        if key in by_path:
            duplicate_count += 1
            current = by_path[key]
            current["size_bytes"] = max(current["size_bytes"], item["size_bytes"])
            if _risk_rank(item["risk"]) > _risk_rank(current["risk"]):
                current["risk"] = item["risk"]
                current["group"] = item["group"]
            current["source"] = "cache_and_large_file_review"
        else:
            by_path[key] = item

    # Action queue entries without exact paths remain qualitative review tasks.
    # They are never added to byte totals.
    for row in (action_queue or {}).get("items", []) or []:
        source = str(row.get("source") or "")
        key = _path_key(source)
        if key and key in by_path:
            continue
        non_path_actions.append({
            "path": source or None,
            "title": str(row.get("title") or "人工复核事项"),
            "source": "ranked_action",
            "size_bytes": None,
            "risk": str(row.get("risk") or "未知"),
            "group": str(row.get("group") or "人工复核"),
            "evidence": str(row.get("evidence") or ""),
            "recommended_action": str(row.get("next_step") or row.get("action") or "先核实证据。"),
            "execution_authorized": False,
        })

    exact_rows = list(by_path.values())
    exact_rows.sort(key=lambda row: (
        _risk_rank(row["risk"]),
        -row["size_bytes"],
        row["title"].casefold(),
        (row["path"] or "").casefold(),
    ))
    non_path_actions.sort(key=lambda row: (
        _risk_rank(row["risk"]), row["title"].casefold()
    ))
    all_rows = exact_rows + non_path_actions
    selected = all_rows[:max(0, min(int(limit), 500))]

    groups: dict[str, dict] = {}
    for row in exact_rows:
        entry = groups.setdefault(row["group"], {"file_count": 0, "unique_logical_bytes": 0})
        entry["file_count"] += 1
        entry["unique_logical_bytes"] += row["size_bytes"]

    return {
        "schema": "cdrivemaster.unified-review.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "execution_authorized": False,
        "items": selected,
        "item_count": len(selected),
        "exact_file_count": len(exact_rows),
        "qualitative_action_count": len(non_path_actions),
        "duplicate_path_evidence_skipped": duplicate_count,
        "unique_exact_file_logical_bytes": sum(row["size_bytes"] for row in exact_rows),
        "groups": groups,
        "verified_reclaim_bytes": 0,
        "notices": [
            "相同 Windows 路径按大小写不敏感规则去重；同一文件不会因多个报告来源重复计数。",
            "只对精确文件路径汇总逻辑大小；目录汇总和分类汇总不加入总量，避免重叠。",
            "逻辑大小不等于实际可释放空间；只有清理事务前后卷级实测净变化才进入收益账本。",
            "本报告仅用于人工复核，不授权删除、迁移、清理或系统设置变更。",
        ],
    }
