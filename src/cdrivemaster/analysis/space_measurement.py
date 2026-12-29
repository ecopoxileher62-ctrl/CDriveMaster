from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path


SPACE_MEASUREMENT_SCHEMA = "cdrivemaster.volume-space-measurement.v1"


def capture_volume_snapshot(path: str | Path) -> dict:
    """Capture filesystem free/total bytes for the volume containing path."""
    target = Path(path).expanduser()
    try:
        resolved = target.resolve(strict=False)
        usage = shutil.disk_usage(resolved)
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "SUCCEEDED",
            "path": str(resolved),
            "total_bytes": int(usage.total),
            "used_bytes": int(usage.used),
            "free_bytes": int(usage.free),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }
    except (OSError, ValueError) as exc:
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "FAILED",
            "path": str(target),
            "error": repr(exc),
            "captured_at": datetime.now(timezone.utc).isoformat(),
        }


def compare_volume_snapshots(before: dict, after: dict) -> dict:
    """Compare free-space readings without claiming the cleanup caused all change."""
    if before.get("status") != "SUCCEEDED" or after.get("status") != "SUCCEEDED":
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "UNVERIFIED",
            "verified_free_space_delta_bytes": None,
            "notice": "清理前或清理后磁盘空间读取失败，无法核实实际空间变化。",
        }
    if before.get("total_bytes") != after.get("total_bytes"):
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "UNVERIFIED",
            "verified_free_space_delta_bytes": None,
            "before": before,
            "after": after,
            "notice": "前后卷容量信息不同，可能发生卷变更；不计算可验证空间变化。",
        }
    delta = int(after["free_bytes"]) - int(before["free_bytes"])
    return {
        "schema": SPACE_MEASUREMENT_SCHEMA,
        "status": "MEASURED",
        "verified_free_space_delta_bytes": delta,
        "before": before,
        "after": after,
        "notice": (
            "这是同一卷清理前后的可用空间净变化，不等同于清理操作单独造成的收益；"
            "扫描、更新、后台程序及其他磁盘活动也可能影响结果。"
        ),
    }
