"""Read-only recovery guidance derived from system-change journal records."""
from __future__ import annotations

from datetime import datetime, timezone


RECOVERY_SCHEMA = "cdrivemaster.recovery-assessment.v1"


def build_recovery_assessment(record: dict) -> dict:
    """Build conservative next steps; never performs rollback or changes system state."""
    operation = str(record.get("operation") or "UNKNOWN")
    status = str(record.get("status") or "UNKNOWN").upper()
    phase = str(record.get("phase") or "UNKNOWN").upper()
    integrity = record.get("_integrity") or {}
    integrity_status = str(integrity.get("status") or "NOT_CHECKED").upper()
    before = record.get("before") or {}
    after = record.get("after") or {}
    details = record.get("details") or {}

    if integrity_status in {"INTEGRITY_MISMATCH", "CORRUPT", "UNSUPPORTED_CHECKSUM"}:
        level = "BLOCKED"
        headline = "记录完整性异常，暂停依赖此记录进行恢复"
        steps = [
            "暂停依赖这条记录进行恢复；不要根据它自动或手动覆盖系统设置。",
            "保留原始日志文件，不要编辑或重新保存它。",
            "通过 Windows 当前设置、系统保护界面和实际文件状态独立核实。",
            "必要时从可信备份或其他已验证记录恢复证据。",
        ]
    elif status == "UNVERIFIED":
        level = "VERIFY_MANUALLY"
        headline = "结果尚未得到独立验证"
        steps = [
            "打开对应 Windows 系统管理界面核对实际状态。",
            "将实际状态与记录中的目标及操作时间比较。",
            "在取得独立证据前，不要将其视为成功，也不要重复执行。",
        ]
    elif status in {"TIMEOUT", "FAILED", "INTERRUPTED", "CORRUPT"} or phase in {"INTERRUPTED", "NEEDS_REVIEW"}:
        level = "REVIEW_REQUIRED"
        headline = "操作未能确认完成，需要先核对当前状态"
        steps = [
            "不要立即重复执行同一项系统操作。",
            "先读取当前 Windows 实际配置，并与操作前记录对照。",
            "确认是否发生部分变更；若状态不一致，先保存当前状态和重要文件。",
            "根据具体操作的专属步骤人工处理，完成后重新运行只读验证。",
        ]
    elif status in {"CONFIGURED_REBOOT_REQUIRED", "AWAITING_REBOOT"} or phase == "AWAITING_REBOOT":
        level = "VERIFY_AFTER_REBOOT"
        headline = "配置已提交，仍需重启后验证实际生效状态"
        steps = [
            "先保存工作并按 Windows 提示正常重启。",
            "重启后重新读取系统配置和正在使用的文件状态。",
            "只有所有核验项通过，才能标记为已验证；命令成功不等于重启后已生效。",
        ]
    elif status == "UNKNOWN":
        level = "VERIFY_MANUALLY"
        headline = "结果尚未得到独立验证"
        steps = [
            "打开对应 Windows 系统管理界面核对实际状态。",
            "将实际状态与记录中的目标及操作时间比较。",
            "在取得独立证据前，不要将其视为成功，也不要重复执行。",
        ]
    elif status in {"SUCCEEDED", "VERIFIED"} and integrity_status not in {"INTEGRITY_MISMATCH", "CORRUPT"}:
        level = "NO_ROLLBACK_INDICATED"
        headline = "记录显示操作已完成；没有自动回滚指示"
        steps = [
            "如系统运行正常，无需为了恢复而再次修改设置。",
            "如需撤销，请先核实当前状态，再使用 Windows 对应设置恢复。",
            "保留此记录作为审计依据。",
        ]
    else:
        level = "MANUAL_ASSESSMENT"
        headline = "无法根据现有记录安全判断恢复动作"
        steps = [
            "先读取当前系统状态。",
            "不要执行自动回滚或重复操作。",
            "补齐当前配置和相关快照后再制定恢复步骤。",
        ]

    operation_steps = {
        "PAGEFILE_MIGRATION": [
            "分页文件：检查记录中的 pre-change 快照路径，并核对快照是否存在、内容是否完整。",
            "在 Windows 中读取 Win32_ComputerSystem 与 Win32_PageFileSetting，并检查当前活动 pagefile.sys。",
            "若刚迁移过，重启后再运行分页文件只读验证；崩溃转储需求未确认前，不要删除系统盘分页文件。",
        ],
        "HIBERNATION_TOGGLE": [
            "休眠：运行 powercfg /a 检查可用睡眠状态，并检查系统卷 hiberfil.sys 是否存在。",
            "不要仅凭文件大小或可用空间变化判断休眠状态；确认当前需求后再决定是否恢复。",
        ],
        "HIBERNATION_MODE_CHANGE": [
            "休眠模式：先通过 powercfg /a 和当前 hiberfil.sys 状态核实实际模式。",
            "如果模式与预期不符，保存工作后再按 Windows 支持的方式手动调整。",
        ],
        "CREATE_SYSTEM_RESTORE_POINT": [
            "系统还原点：打开“创建还原点”中的系统保护界面，核对时间、描述和序列号。",
            "还原点不是个人文件备份；重要文件仍需独立备份。",
        ],
    }.get(operation, [])

    if operation_steps:
        steps.extend(operation_steps)

    return {
        "schema": RECOVERY_SCHEMA,
        "record_id": record.get("record_id"),
        "operation": operation,
        "status": status,
        "phase": phase,
        "integrity_status": integrity_status,
        "level": level,
        "headline": headline,
        "steps": steps,
        "evidence": {
            "before_state_available": bool(before),
            "after_state_available": bool(after),
            "snapshot_path": before.get("prechange_snapshot_path") or details.get("prechange_snapshot_path"),
            "record_updated_at": record.get("updated_at"),
        },
        "read_only": True,
        "automatic_rollback": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "notice": "本评估仅生成检查与人工恢复指引，不会执行命令、修改系统设置或回滚文件。",
    }
