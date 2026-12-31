from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


LEDGER_SCHEMA = "cdrivemaster.space-ledger.v1"
SUCCESS_STATUSES = {
    "CACHE_EVACUATED_BACKUP_RETAINED",
    "SUCCEEDED",
    "SUCCESS",
    "COMPLETED",
}
MAX_LEDGER_BYTES = 8 * 1024 * 1024


def default_ledger_path(environ: dict | None = None) -> Path:
    env = os.environ if environ is None else environ
    root = env.get("LOCALAPPDATA")
    if root:
        return Path(root) / "CDriveMaster" / "space-ledger.json"
    return Path.home() / ".cdrivemaster" / "space-ledger.json"


def _measured_delta(payload: dict) -> int | None:
    candidates = [
        payload.get("measured_net_free_delta_bytes"),
        payload.get("measured_volume_free_delta"),
    ]
    measured = payload.get("measured_space_delta")
    if isinstance(measured, dict):
        candidates.append(measured.get("net_free_delta_bytes"))
    for value in candidates:
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return int(value)
    return None


def _drive(value) -> str | None:
    return value.upper() if isinstance(value, str) and re.fullmatch(r"[A-Za-z]:", value) else None


def _scoped_measurement(block) -> tuple[str | None, int | None]:
    if not isinstance(block, dict) or block.get("status") != "MEASURED":
        return None, None
    delta = block.get("verified_free_space_delta_bytes")
    if type(delta) is not int:
        return None, None
    return _drive(block.get("volume_drive")), delta


def _identity(payload: dict, action: str, delta: int | None) -> str:
    stable = {
        "schema": payload.get("schema"),
        "created_at": payload.get("created_at"),
        "completed_at": payload.get("completed_at"),
        "action": action,
        "source": payload.get("source"),
        "application": payload.get("application"),
        "journal": payload.get("journal"),
        "command": payload.get("command"),
        "status": payload.get("status"),
        "measured_delta_bytes": delta,
    }
    raw = json.dumps(stable, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    if path.is_symlink():
        raise ValueError("空间账本不能是符号链接")
    if path.stat().st_size > MAX_LEDGER_BYTES:
        raise ValueError("空间账本超过安全读取上限；请先归档后再写入")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != LEDGER_SCHEMA:
        raise ValueError("空间账本格式不受支持")
    rows = data.get("events")
    if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
        raise ValueError("空间账本事件列表无效")
    return rows


def _atomic_write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": LEDGER_SCHEMA,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "event_count": len(rows),
        "events": rows,
    }
    fd, temporary_name = tempfile.mkstemp(prefix=".space-ledger-", suffix=".tmp", dir=str(path.parent))
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def record_space_event(payload: dict, *, action: str | None = None,
                       ledger_path: str | Path | None = None) -> dict:
    """
    Persist measured volume deltas as an audit event.
    Missing measurements remain null; logical candidate bytes are never substituted.
    Replayed identical transaction results are deduplicated by a stable event hash.
    """
    if not isinstance(payload, dict):
        raise TypeError("空间账本只接受结构化事务结果")
    status = str(payload.get("status", "UNKNOWN"))
    resolved_action = str(action or payload.get("application") or payload.get("schema") or "maintenance")
    delta = _measured_delta(payload)
    block = payload.get("space_measurement")
    if not isinstance(block, dict):
        block = payload.get("space_measurement_at_timeout")
    measured_volume, scoped_delta = _scoped_measurement(block)
    if delta is None:
        delta = scoped_delta
    if scoped_delta != delta:
        measured_volume = None
    backup_volume, backup_delta = _scoped_measurement(payload.get("backup_space_measurement"))
    event_id = _identity(payload, resolved_action, delta)
    path = Path(ledger_path) if ledger_path is not None else default_ledger_path()
    rows = _load(path)
    if any(row.get("event_id") == event_id for row in rows):
        return {
            "recorded": False,
            "duplicate": True,
            "event_id": event_id,
            "event_count": len(rows),
            "ledger_path": str(path),
        }

    row = {
        "event_id": event_id,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "action": resolved_action,
        "status": status,
        "successful": status in SUCCESS_STATUSES,
        "measured_net_free_delta_bytes": delta,
        "measured_volume": measured_volume,
        "backup_measured_volume": backup_volume,
        "backup_measured_delta_bytes": backup_delta,
        "logical_bytes_evacuated": (
            int(payload["logical_bytes_evacuated"])
            if isinstance(payload.get("logical_bytes_evacuated"), (int, float))
            and not isinstance(payload.get("logical_bytes_evacuated"), bool)
            else None
        ),
        "application": payload.get("application"),
        "source": payload.get("source"),
        "journal": payload.get("journal"),
        "schema": payload.get("schema"),
        "candidate_reclaim_upper_bound_bytes": (
            int(payload["candidate_reclaim_upper_bound_bytes"])
            if isinstance(payload.get("candidate_reclaim_upper_bound_bytes"), (int, float))
            and not isinstance(payload.get("candidate_reclaim_upper_bound_bytes"), bool)
            else None
        ),
        "backup_directory": payload.get("backup_directory"),
        "backup_verified": payload.get("backup_verified"),
        "backup_retained": payload.get("backup_retained"),
        "source_files_deleted": payload.get("source_files_deleted"),
        "error": payload.get("error"),
        "notice": (
            "卷级可用空间净变化为实测值；同期系统活动可能影响结果。"
            if delta is not None else "本事务没有提供可用空间实测值；未用逻辑文件大小代替。"
        ),
    }
    rows.append(row)
    _atomic_write(path, rows)
    summary = summarize_space_ledger(path)
    return {
        "recorded": True,
        "duplicate": False,
        "event_id": event_id,
        "event_count": summary["event_count"],
        "ledger_path": str(path),
        "summary": summary,
    }


def summarize_space_ledger(ledger_path: str | Path | None = None) -> dict:
    path = Path(ledger_path) if ledger_path is not None else default_ledger_path()
    rows = _load(path)
    measured = [r for r in rows if isinstance(r.get("measured_net_free_delta_bytes"), int)]
    successful = [r for r in measured if r.get("successful")]
    total = sum(int(r["measured_net_free_delta_bytes"]) for r in successful)
    positive = sum(max(0, int(r["measured_net_free_delta_bytes"])) for r in successful)
    negative = sum(min(0, int(r["measured_net_free_delta_bytes"])) for r in successful)
    by_volume: dict[str, int] = {}
    unattributed = 0
    for row in rows:
        if not row.get("successful"):
            continue
        unknown = False
        for drive_key, delta_key in (("measured_volume", "measured_net_free_delta_bytes"),
                                     ("backup_measured_volume", "backup_measured_delta_bytes")):
            delta = row.get(delta_key)
            if type(delta) is not int:
                continue
            drive = _drive(row.get(drive_key))
            if drive is None:
                unknown = True
            else:
                by_volume[drive] = by_volume.get(drive, 0) + delta
        unattributed += int(unknown)
    return {
        "schema": LEDGER_SCHEMA,
        "successful_net_free_delta_by_volume": dict(sorted(by_volume.items())),
        "unattributed_successful_measurement_count": unattributed,
        "event_count": len(rows),
        "measured_event_count": len(measured),
        "successful_measured_event_count": len(successful),
        "successful_net_free_delta_bytes": total,
        "successful_positive_delta_bytes": positive,
        "successful_negative_delta_bytes": negative,
        "unmeasured_event_count": sum(1 for r in rows if r.get("measured_net_free_delta_bytes") is None),
        "failed_event_count": sum(1 for r in rows if not r.get("successful")),
        "backup_verified_event_count": sum(1 for r in rows if r.get("backup_verified") is True),
        "rollback_incomplete_event_count": sum(
            1 for r in rows if r.get("status") == "CLEANUP_FAILED_ROLLBACK_INCOMPLETE"
        ),
        "ledger_path": str(path),
        "notice": "按卷汇总成功事务的已归属实测净变化（含已测备份占用）；旧记录或未知卷不计入各卷。累计不是当前空间或纯清理收益。",
    }


def list_space_events(ledger_path: str | Path | None = None, *, limit: int = 500) -> dict:
    """Return newest-first bounded ledger events for a read-only history view."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000:
        raise ValueError("历史记录读取上限必须在 1 到 5000 之间")
    path = Path(ledger_path) if ledger_path is not None else default_ledger_path()
    rows = _load(path)
    ordered = sorted(
        enumerate(rows),
        key=lambda pair: (str(pair[1].get("recorded_at") or ""), pair[0]),
        reverse=True,
    )
    selected = [dict(row) for _, row in ordered[:limit]]
    summary = summarize_space_ledger(path)
    return {
        "schema": LEDGER_SCHEMA,
        "events": selected,
        "returned_count": len(selected),
        "total_count": len(rows),
        "truncated": len(rows) > len(selected),
        "summary": summary,
        "ledger_path": str(path),
        "notice": "历史记录为只读审计数据；卷级净变化可能受同期系统活动影响。",
    }
