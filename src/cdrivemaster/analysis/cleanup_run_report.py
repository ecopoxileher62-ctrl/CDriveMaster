"""Normalize cleanup outcomes and persist auditable measured-space events."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .space_ledger import record_space_event

REPORT_SCHEMA = "cdrivemaster.cleanup-run-report.v1"


def build_cleanup_run_report(
    result: dict,
    *,
    action: str,
    ledger_path: str | Path | None = None,
) -> dict:
    """Create a consistent report and persist it to the existing space ledger.

    A missing measurement remains null; logical bytes are never substituted.
    """
    if not isinstance(result, dict):
        raise TypeError("清理结果必须是结构化对象")
    measurement = result.get("space_measurement")
    if not isinstance(measurement, dict):
        measurement = result.get("space_measurement_at_timeout")
    if isinstance(measurement, dict):
        delta = measurement.get("verified_free_space_delta_bytes")
    else:
        delta = result.get("actual_free_space_delta_bytes")
    if isinstance(delta, bool) or not isinstance(delta, (int, float)):
        delta = None

    logical = result.get("removed_logical_bytes")
    if logical is None:
        logical = result.get("removed_bytes")
    if logical is None:
        logical = result.get("logical_bytes_evacuated")
    if isinstance(logical, bool) or not isinstance(logical, (int, float)):
        logical = None

    source = result.get("path") or result.get("source")
    if source is None and result.get("application"):
        source = result.get("application")

    ledger_payload = {
        **result,
        "schema": str(result.get("schema") or REPORT_SCHEMA),
        "source": str(source) if source is not None else None,
        "measured_net_free_delta_bytes": int(delta) if delta is not None else None,
        "logical_bytes_evacuated": int(logical) if logical is not None else None,
    }
    persistence_error = None
    ledger_result = None
    try:
        ledger_result = record_space_event(
            ledger_payload, action=action, ledger_path=ledger_path
        )
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        persistence_error = repr(exc)

    status = str(result.get("status") or "UNKNOWN")
    removed_count = result.get("removed_file_count")
    if removed_count is None:
        removed_count = result.get("removed_files")
    failed_count = result.get("failed_count")
    if failed_count is None:
        failed_count = len(result.get("failures") or [])

    return {
        "schema": REPORT_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "status": status,
        "source": str(source) if source is not None else None,
        "removed_file_count": removed_count,
        "failed_count": failed_count,
        "logical_deleted_bytes": int(logical) if logical is not None else None,
        "measured_net_free_delta_bytes": int(delta) if delta is not None else None,
        "measurement_status": (
            measurement.get("status") if isinstance(measurement, dict)
            else ("MEASURED" if delta is not None else "UNVERIFIED")
        ),
        "measurement_notice": (
            measurement.get("notice") if isinstance(measurement, dict)
            else "没有可用的卷级空间实测值；不会以逻辑删除量代替。"
        ),
        "ledger_recorded": bool(ledger_result and ledger_result.get("recorded")),
        "ledger_duplicate": bool(ledger_result and ledger_result.get("duplicate")),
        "ledger_event_id": ledger_result.get("event_id") if ledger_result else None,
        "ledger_path": ledger_result.get("ledger_path") if ledger_result else (
            str(ledger_path) if ledger_path is not None else None
        ),
        "ledger_error": persistence_error,
        "execution_performed": bool(result.get("execution_performed", status not in {"PREVIEW", "DRY_RUN"})),
        "original_result": result,
        "notice": (
            "清理结果报告。卷级净变化可能受同期系统活动影响；未测量时保持未知。"
            "历史账本写入失败不会改变已执行清理的结果，但必须提示用户。"
        ),
    }
