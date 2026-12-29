from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePosixPath


SCHEMA = "cdrivemaster.cache-file-preview-summary.v1"


def summarize_cache_file_preview(plan: dict, *, now_ns: int | None = None) -> dict:
    """Summarize a file-level cleanup plan; never turn logical bytes into verified savings."""
    if not isinstance(plan, dict) or plan.get("schema") != "cdrivemaster.cache-cleanup-plan.v1":
        raise ValueError("需要有效的文件级缓存清理预检计划")
    manifest = plan.get("manifest")
    if not isinstance(manifest, list):
        raise ValueError("预检文件清单无效")

    extensions = Counter()
    total = 0
    oldest_mtime = None
    newest_mtime = None
    files = []
    for row in manifest:
        size = int(row.get("size_bytes", -1))
        mtime_ns = int(row.get("mtime_ns", -1))
        relative = str(row.get("relative_path", ""))
        if size < 0 or mtime_ns < 0 or not relative:
            raise ValueError("预检文件清单包含无效大小、时间或路径")
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("预检文件清单包含越界路径")
        ext = path.suffix.lower() or "[无扩展名]"
        extensions[ext] += size
        total += size
        oldest_mtime = mtime_ns if oldest_mtime is None else min(oldest_mtime, mtime_ns)
        newest_mtime = mtime_ns if newest_mtime is None else max(newest_mtime, mtime_ns)
        files.append({
            "relative_path": relative,
            "size_bytes": size,
            "mtime_ns": mtime_ns,
            "sha256_present": bool(row.get("sha256")),
        })

    if total != int(plan.get("total_bytes", -1)) or len(files) != int(plan.get("file_count", -1)):
        raise ValueError("文件级清单与预检汇总不一致")

    largest = sorted(files, key=lambda row: (-row["size_bytes"], row["relative_path"].casefold()))[:10]
    complete_hashes = all(row["sha256_present"] for row in files)
    capacity_ok = bool(plan.get("capacity_ok"))
    rejected_count = len(plan.get("rejected") or [])
    eligible_for_review = bool(files) and capacity_ok and rejected_count == 0 and complete_hashes

    return {
        "schema": SCHEMA,
        "application": str(plan.get("application") or "未知应用"),
        "source": str(plan.get("source") or ""),
        "file_count": len(files),
        "logical_bytes_in_manifest": total,
        "extension_count": len(extensions),
        "bytes_by_extension": dict(sorted(extensions.items())),
        "largest_files": largest,
        "oldest_mtime_ns": oldest_mtime,
        "newest_mtime_ns": newest_mtime,
        "sha256_complete": complete_hashes,
        "rejected_count": rejected_count,
        "backup_capacity_ok": capacity_ok,
        "status": "READY_FOR_USER_REVIEW" if eligible_for_review else "BLOCKED_OR_EMPTY",
        "candidate_reclaim_upper_bound_bytes": total if eligible_for_review else 0,
        "verified_reclaim_bytes": 0,
        "execution_authorized": False,
        "execution_performed": False,
        "notice": (
            "这是已枚举文件的逻辑大小与预检上限，不是已释放空间；实际净变化只能在用户确认执行后通过卷可用空间前后测量。"
            "清理前仍须复核应用占用、文件快照、跨卷备份容量和哈希。"
        ),
    }
