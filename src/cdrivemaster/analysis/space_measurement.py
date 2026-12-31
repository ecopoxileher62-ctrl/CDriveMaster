from __future__ import annotations

import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path


SPACE_MEASUREMENT_SCHEMA = "cdrivemaster.volume-space-measurement.v1"


def _local_drive(resolved: Path, device: int) -> str | None:
    """Attribute a reading only to a verified local drive root, not a mount alias."""
    if os.name != "nt" or not re.fullmatch(r"[A-Za-z]:", resolved.drive) or device <= 0:
        return None
    try:
        return resolved.drive.upper() if Path(resolved.anchor).stat().st_dev == device else None
    except OSError:
        return None


def capture_volume_snapshot(path: str | Path) -> dict:
    """Capture filesystem free/total bytes for the volume containing path."""
    target = Path(path).expanduser()
    try:
        resolved = target.resolve(strict=False)
        usage = shutil.disk_usage(resolved)
        device = int(resolved.stat().st_dev)
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "SUCCEEDED",
            "path": str(resolved),
            "volume_device": device,
            "volume_drive": _local_drive(resolved, device),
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
    def valid(snapshot: dict) -> bool:
        path = snapshot.get("path")
        device = snapshot.get("volume_device")
        total = snapshot.get("total_bytes")
        free = snapshot.get("free_bytes")
        return (isinstance(path, str) and bool(path.strip())
                and type(device) is int and device >= 0
                and type(total) is int and total > 0
                and type(free) is int and 0 <= free <= total)

    if (not valid(before) or not valid(after)
            or os.path.normcase(before["path"]) != os.path.normcase(after["path"])
            or before["volume_device"] != after["volume_device"]
            or before["total_bytes"] != after["total_bytes"]):
        return {
            "schema": SPACE_MEASUREMENT_SCHEMA,
            "status": "UNVERIFIED",
            "verified_free_space_delta_bytes": None,
            "before": before,
            "after": after,
            "notice": "前后测量目标、卷标识或容量不一致，或测量数据无效；不计算可验证空间变化。",
        }
    delta = int(after["free_bytes"]) - int(before["free_bytes"])
    return {
        "schema": SPACE_MEASUREMENT_SCHEMA,
        "status": "MEASURED",
        "verified_free_space_delta_bytes": delta,
        "volume_drive": before.get("volume_drive") if before.get("volume_drive") == after.get("volume_drive") else None,
        "before": before,
        "after": after,
        "notice": (
            "这是同一卷清理前后的可用空间净变化，不等同于清理操作单独造成的收益；"
            "扫描、更新、后台程序及其他磁盘活动也可能影响结果。"
        ),
    }
