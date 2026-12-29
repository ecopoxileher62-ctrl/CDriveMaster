from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def capture_space_snapshot(root: str = "C:/", label: str = "manual") -> dict:
    usage = shutil.disk_usage(root)
    return {
        "schema": "cdrivemaster.space-snapshot.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "total_bytes": int(usage.total),
        "used_bytes": int(usage.total - usage.free),
        "free_bytes": int(usage.free),
        "label": str(label),
    }


def save_space_snapshot(snapshot: dict, history_path: str | Path) -> dict:
    if snapshot.get("schema") != "cdrivemaster.space-snapshot.v1":
        raise ValueError("空间快照格式不正确")
    path = Path(history_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if path.exists():
        try:
            history = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                raise ValueError("历史记录必须是列表")
        except (json.JSONDecodeError, OSError) as exc:
            raise ValueError("历史记录损坏；为避免覆盖，拒绝写入") from exc
    history.append(snapshot)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return {"saved": True, "history_count": len(history), "path": str(path)}


def compare_space_snapshots(before: dict, after: dict) -> dict:
    if before.get("schema") != "cdrivemaster.space-snapshot.v1" or after.get("schema") != "cdrivemaster.space-snapshot.v1":
        raise ValueError("快照格式不正确")
    if str(before.get("root")).casefold() != str(after.get("root")).casefold():
        raise ValueError("不能比较不同卷")
    delta = int(after["free_bytes"]) - int(before["free_bytes"])
    return {
        "schema": "cdrivemaster.space-comparison.v1",
        "root": before["root"],
        "before": before,
        "after": after,
        "free_space_delta_bytes": delta,
        "used_space_delta_bytes": int(before["used_bytes"]) - int(after["used_bytes"]),
        "classification": (
            "净增加可用空间" if delta > 0 else
            "净减少可用空间" if delta < 0 else "可用空间无变化"
        ),
        "attribution": "仅为两个时间点之间卷级净变化；不能单独归因于某一项清理操作。",
        "observed_net_free_space_gain_bytes": max(0, delta),
        "verified_reclaimed_bytes": None,
        "attribution_status": "UNATTRIBUTED_VOLUME_LEVEL_CHANGE",
        "attribution_warning": (
            "两个时间点之间可能发生 Windows 更新、应用写入、下载、缓存增长等活动；"
            "因此卷级净变化不能证明由某项清理操作单独造成。"
        ),
    }


def compare_history(history_path: str | Path, root: str = "C:/") -> dict:
    path = Path(history_path)
    history = json.loads(path.read_text(encoding="utf-8"))
    matches = [x for x in history if str(x.get("root")).casefold() == str(root).casefold()]
    if len(matches) < 2:
        raise ValueError("该卷至少需要两条空间快照才能比较")
    return compare_space_snapshots(matches[-2], matches[-1])



def begin_space_operation(root: str = "C:/", operation_id: str = "",
                          operation_type: str = "unspecified") -> dict:
    """Capture the immediate pre-operation volume state with an explicit operation ID."""
    import uuid
    snapshot = capture_space_snapshot(root, label=f"operation-before:{operation_type}")
    return {
        "schema": "cdrivemaster.space-operation.v1",
        "operation_id": operation_id or str(uuid.uuid4()),
        "operation_type": str(operation_type),
        "root": str(root),
        "started_at": snapshot["captured_at"],
        "before": snapshot,
        "after": None,
        "observed_net_free_space_gain_bytes": None,
        "verified_reclaimed_bytes": None,
        "status": "IN_PROGRESS",
        "attribution": "尚未完成操作；未计算收益。",
    }


def finish_space_operation(operation: dict) -> dict:
    """Capture post-operation volume state and report an unattributed observed delta."""
    if operation.get("schema") != "cdrivemaster.space-operation.v1":
        raise ValueError("空间操作记录格式不正确")
    if operation.get("status") != "IN_PROGRESS" or operation.get("after") is not None:
        raise ValueError("该空间操作已结束或状态无效")
    after = capture_space_snapshot(
        operation["root"], label=f"operation-after:{operation['operation_type']}"
    )
    comparison = compare_space_snapshots(operation["before"], after)
    operation = dict(operation)
    operation["after"] = after
    operation["completed_at"] = after["captured_at"]
    operation["observed_net_free_space_gain_bytes"] = comparison["free_space_delta_bytes"]
    operation["verified_reclaimed_bytes"] = None
    operation["status"] = "OBSERVED"
    operation["attribution"] = (
        "仅记录操作前后紧邻的卷级净变化。后台写入/删除、更新、下载、文件系统延迟等"
        "仍可能影响结果；除非有独立对象级证据，不标记为单项清理已验证收益。"
    )
    operation["comparison"] = comparison
    return operation


def append_space_operation(operation: dict, history_path: str | Path) -> dict:
    if operation.get("schema") != "cdrivemaster.space-operation.v1":
        raise ValueError("空间操作记录格式不正确")
    if operation.get("status") not in {"OBSERVED", "IN_PROGRESS"}:
        raise ValueError("空间操作状态无效")
    path = Path(history_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if path.exists():
        try:
            history = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(history, list):
                raise ValueError("历史记录必须是列表")
        except (json.JSONDecodeError, OSError) as exc:
            raise ValueError("操作历史损坏；为避免覆盖，拒绝写入") from exc
    if any(x.get("operation_id") == operation.get("operation_id") for x in history):
        raise ValueError("operation_id 已存在，拒绝重复写入")
    history.append(operation)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return {"saved": True, "history_count": len(history), "path": str(path)}
