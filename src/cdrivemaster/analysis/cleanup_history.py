from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .space_ledger import list_space_events


def build_history_view(ledger_path: str | Path | None = None, *, limit: int = 500) -> dict:
    result = list_space_events(ledger_path, limit=limit)
    events = result["events"]
    return {
        **result,
        "display_events": [
            {
                "event_id": row.get("event_id"),
                "recorded_at": row.get("recorded_at") or "",
                "action": row.get("action") or "维护操作",
                "status": row.get("status") or "UNKNOWN",
                "successful": bool(row.get("successful")),
                "logical_bytes": row.get("logical_bytes_evacuated"),
                "measured_delta_bytes": row.get("measured_net_free_delta_bytes"),
                "measured_volume": row.get("measured_volume"),
                "backup_measured_volume": row.get("backup_measured_volume"),
                "backup_measured_delta_bytes": row.get("backup_measured_delta_bytes"),
                "backup_verified": row.get("backup_verified"),
                "backup_retained": row.get("backup_retained"),
                "rollback_incomplete": row.get("status") == "CLEANUP_FAILED_ROLLBACK_INCOMPLETE",
                "source": row.get("source"),
                "backup_directory": row.get("backup_directory"),
                "journal": row.get("journal"),
                "error": row.get("error"),
                "notice": row.get("notice"),
            }
            for row in events
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def filter_history_events(
    events: list[dict],
    *,
    query: str = "",
    status: str = "全部",
    date_from: str = "",
    date_to: str = "",
) -> list[dict]:
    """Filter already-loaded history rows without mutating or hiding the source ledger."""
    query = str(query or "").strip().casefold()
    status = str(status or "全部")
    date_from = str(date_from or "").strip()
    date_to = str(date_to or "").strip()
    for label, value in (("开始日期", date_from), ("结束日期", date_to)):
        if value:
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError(f"{label}格式必须为 YYYY-MM-DD") from exc
    if date_from and date_to and date_from > date_to:
        raise ValueError("开始日期不能晚于结束日期")
    selected = []
    for row in events:
        recorded = str(row.get("recorded_at") or "")
        day = recorded[:10]
        if date_from and (not day or day < date_from):
            continue
        if date_to and (not day or day > date_to):
            continue
        successful = bool(row.get("successful"))
        if status == "成功" and not successful:
            continue
        if status == "失败" and successful:
            continue
        if status == "未测量" and row.get("measured_delta_bytes") is not None:
            continue
        haystack = " ".join(str(row.get(key) or "") for key in (
            "action", "status", "source", "backup_directory", "error"
        )).casefold()
        if query and query not in haystack:
            continue
        selected.append(row)
    return selected
