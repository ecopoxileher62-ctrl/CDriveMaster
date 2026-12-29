from __future__ import annotations

from datetime import datetime, timezone
from pathlib import PureWindowsPath


REPORT_SCHEMA = "cdrivemaster.cleanup-transaction-report.v1"


def build_cleanup_transaction_report(payload: dict, *, action: str | None = None) -> dict:
    """Normalize cleanup outcomes into one honest, auditable report shape."""
    if not isinstance(payload, dict):
        raise TypeError("清理事务报告需要结构化结果")
    status = str(payload.get("status") or "UNKNOWN")
    logical = payload.get("logical_bytes_evacuated")
    if not isinstance(logical, (int, float)) or isinstance(logical, bool):
        logical = payload.get("deleted_logical_bytes")
    if not isinstance(logical, (int, float)) or isinstance(logical, bool):
        logical = None

    measured = payload.get("measured_net_free_delta_bytes")
    if measured is None:
        measured = payload.get("measured_volume_free_delta")
    measured_block = payload.get("measured_space_delta")
    if measured is None and isinstance(measured_block, dict):
        measured = measured_block.get("net_free_delta_bytes")
    if isinstance(measured, bool) or not isinstance(measured, (int, float)):
        measured = None
    else:
        measured = int(measured)

    planned = payload.get("candidate_reclaim_upper_bound_bytes")
    if isinstance(planned, bool) or not isinstance(planned, (int, float)):
        planned = None
    else:
        planned = int(planned)

    successful = status in {
        "CACHE_EVACUATED_BACKUP_RETAINED", "SUCCEEDED", "SUCCESS", "COMPLETED"
    }
    if measured is None:
        measurement_status = "UNMEASURED"
    elif measured > 0:
        measurement_status = "NET_INCREASE_OBSERVED"
    elif measured < 0:
        measurement_status = "NET_DECREASE_OBSERVED"
    else:
        measurement_status = "NO_NET_CHANGE_OBSERVED"

    report = {
        "schema": REPORT_SCHEMA,
        "report_created_at": datetime.now(timezone.utc).isoformat(),
        "action": str(action or payload.get("application") or payload.get("schema") or "maintenance"),
        "transaction_status": status,
        "successful": successful,
        "application": payload.get("application"),
        "source": payload.get("source"),
        "backup_directory": payload.get("backup_directory"),
        "journal": payload.get("journal"),
        "planned_candidate_upper_bound_bytes": planned,
        "logical_bytes_processed": int(logical) if logical is not None else None,
        "measured_net_free_delta_bytes": measured,
        "measurement_status": measurement_status,
        "file_count": payload.get("files_backed_up_and_deleted", payload.get("deleted_file_count")),
        "backup_verified": payload.get("backup_verified"),
        "backup_retained": payload.get("backup_retained"),
        "source_files_deleted": payload.get("source_files_deleted"),
        "rollback_status": (
            "INCOMPLETE" if status == "CLEANUP_FAILED_ROLLBACK_INCOMPLETE"
            else "RESTORED" if "RESTORED" in status
            else "NOT_REPORTED"
        ),
        "error": payload.get("error"),
        "notice": (
            "实测值是操作前后卷可用空间净变化，不保证全部由本事务单独造成；"
            "逻辑文件大小、候选上限和实际净变化分别记录。"
        ),
    }
    report["impact_analysis"] = build_cleanup_impact_analysis(report)
    return report


def build_cleanup_impact_analysis(report: dict) -> dict:
    """Explain planned, logical, and observed space figures without conflating them."""
    if not isinstance(report, dict):
        raise TypeError("清理影响分析需要结构化事务报告")
    planned = report.get("planned_candidate_upper_bound_bytes")
    logical = report.get("logical_bytes_processed")
    observed = report.get("measured_net_free_delta_bytes")

    def number(value):
        return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    planned = number(planned)
    logical = number(logical)
    observed = number(observed)

    source = str(report.get("source") or "")
    backup = str(report.get("backup_directory") or "")
    source_drive = PureWindowsPath(source).drive.casefold()
    backup_drive = PureWindowsPath(backup).drive.casefold()
    if source_drive and backup_drive:
        backup_same_volume = source_drive == backup_drive
    else:
        backup_same_volume = None

    if observed is None:
        observed_label = "未测量"
    elif observed > 0:
        observed_label = "卷可用空间净增加"
    elif observed < 0:
        observed_label = "卷可用空间净减少"
    else:
        observed_label = "卷可用空间无净变化"

    cautions = [
        "候选回收上限是预估边界，不是承诺收益。",
        "逻辑处理大小不等于实际释放空间。",
        "卷级净变化可能受到 Windows 更新、后台写入、下载和其他进程影响，不能单独归因于本次操作。",
    ]
    if backup_same_volume is True and report.get("backup_retained") is True:
        cautions.append(
            "备份保留在源文件同一卷：源文件移入备份并不会等同于释放该卷空间；"
            "以卷级实测净变化为准，不能把已搬入备份的逻辑大小算作释放量。"
        )
    elif backup_same_volume is None and report.get("backup_retained") is True:
        cautions.append("备份所在卷无法确认；不得推断备份是否占用 C 盘空间。")

    if observed is None:
        conclusion = "没有可用的前后卷级测量，不能报告实际释放收益。"
    elif observed > 0:
        conclusion = f"观察到卷可用空间净增加 {observed} 字节；这不是本操作的独立因果证明。"
    elif observed < 0:
        conclusion = f"观察到卷可用空间净减少 {abs(observed)} 字节；应检查备份位置及后台磁盘活动。"
    else:
        conclusion = "观察窗口内卷可用空间没有净变化；不代表文件没有被处理。"

    return {
        "schema": "cdrivemaster.cleanup-impact-analysis.v1",
        "planned_candidate_upper_bound_bytes": planned,
        "logical_bytes_processed": logical,
        "observed_net_free_delta_bytes": observed,
        "observed_result": observed_label,
        "backup_same_volume_as_source": backup_same_volume,
        "backup_retained": report.get("backup_retained"),
        "conclusion": conclusion,
        "cautions": cautions,
        "verified_single_action_reclaim_bytes": None,
        "notice": "只有独立对象级证据和可靠测量链路才能证明单项操作的因果释放量；本报告不虚构该数值。",
    }
