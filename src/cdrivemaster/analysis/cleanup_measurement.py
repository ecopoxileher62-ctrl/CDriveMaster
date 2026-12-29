"""Consistent, conservative measurement of free-space changes around cleanup."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil


MEASUREMENT_SCHEMA = "cdrivemaster.cleanup-space-measurement.v1"


def capture_free_space(path: str | Path, *, reader=shutil.disk_usage) -> dict:
    target = Path(path).expanduser()
    try:
        resolved = target.resolve(strict=False)
        usage = reader(resolved)
        return {
            "status": "SUCCEEDED",
            "path": str(resolved),
            "total_bytes": int(usage.total),
            "free_bytes": int(usage.free),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {
            "status": "FAILED",
            "path": str(target),
            "error": repr(exc),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }


def compare_free_space(before: dict, after: dict) -> dict:
    if before.get("status") != "SUCCEEDED" or after.get("status") != "SUCCEEDED":
        return {
            "schema": MEASUREMENT_SCHEMA,
            "status": "UNVERIFIED",
            "verified_free_space_delta_bytes": None,
            "notice": "清理前或清理后无法读取卷空间，实际变化未能核实。",
        }
    if (before.get("path", "").casefold() != after.get("path", "").casefold()
            or before.get("total_bytes") != after.get("total_bytes")):
        return {
            "schema": MEASUREMENT_SCHEMA,
            "status": "UNVERIFIED",
            "verified_free_space_delta_bytes": None,
            "before": before,
            "after": after,
            "notice": "前后测量目标或卷容量不一致，拒绝计算空间变化。",
        }
    delta = int(after["free_bytes"]) - int(before["free_bytes"])
    return {
        "schema": MEASUREMENT_SCHEMA,
        "status": "MEASURED",
        "verified_free_space_delta_bytes": delta,
        "before": before,
        "after": after,
        "notice": (
            "这是同一卷清理前后的可用空间净变化，不等于清理操作单独造成的收益；"
            "系统更新、后台程序、缓存重建及其他磁盘活动均可能影响结果。"
        ),
    }
