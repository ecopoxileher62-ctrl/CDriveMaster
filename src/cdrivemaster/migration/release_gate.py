from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path


HEALTH_SCHEMA = "cdrivemaster.application-health.v1"
RESTORE_SCHEMA = "cdrivemaster.restore-drill.v1"


def build_source_release_review(
    reverification: dict,
    application_health: dict,
    restore_drill: dict,
    reviewed_by_user: bool = False,
) -> dict:
    """
    Build a fail-closed evidence review. This never deletes, moves, or switches data.
    A positive result only permits a separate, future source-release transaction.
    """
    blockers: list[str] = []

    if reverification.get("ready_for_manual_release_review") is not True:
        blockers.append("迁移副本二次复核未通过")
    if reverification.get("source_deleted") is not False:
        blockers.append("源目录状态不符合未删除预期")
    if reverification.get("deletion_authorized") is True:
        blockers.append("二次复核报告不应包含删除授权")
    if reverification.get("different_volume") is not True:
        blockers.append("未证明备份位于不同磁盘卷")
    source = str(reverification.get("source", ""))
    target = str(reverification.get("staging_directory", ""))
    if not source or not target:
        blockers.append("二次复核报告缺少源目录或目标目录")

    if application_health.get("schema") != HEALTH_SCHEMA:
        blockers.append("缺少受支持格式的应用健康检查报告")
    if application_health.get("status") != "PASS":
        blockers.append("应用健康检查未通过")
    if not str(application_health.get("application_id", "")).strip():
        blockers.append("应用健康报告缺少应用标识")
    if not str(application_health.get("adapter_id", "")).strip():
        blockers.append("应用健康报告缺少专用检查适配器标识")
    if not str(application_health.get("application_version", "")).strip():
        blockers.append("应用健康报告缺少版本信息")
    health_checks = application_health.get("checks")
    if not isinstance(health_checks, list) or not health_checks:
        blockers.append("应用健康报告没有具体检查项")
    elif any(
        not isinstance(item, dict)
        or item.get("status") != "PASS"
        or not str(item.get("evidence", "")).strip()
        for item in health_checks
    ):
        blockers.append("应用健康报告存在未通过或缺少证据的检查项")
    tested_target = str(application_health.get("tested_target", ""))
    if target and tested_target != target:
        blockers.append("应用健康报告测试的目标目录与本次迁移目标不一致")
    tested_source = str(application_health.get("source", ""))
    if source and tested_source != source:
        blockers.append("应用健康报告对应的源目录与本次迁移源不一致")

    if restore_drill.get("schema") != RESTORE_SCHEMA:
        blockers.append("缺少受支持格式的独立恢复演练报告")
    if restore_drill.get("status") != "PASS":
        blockers.append("独立恢复演练未通过")
    if restore_drill.get("hashes_verified") is not True:
        blockers.append("恢复演练未证明哈希校验通过")
    try:
        restored = Path(str(restore_drill.get("restored_to", ""))).resolve(strict=True)
        if not restored.is_dir():
            blockers.append("恢复演练目标不是可访问目录")
        if source:
            src = Path(source).resolve(strict=True)
            if restored == src or src in restored.parents:
                blockers.append("恢复演练目录位于源目录内部")
    except (OSError, RuntimeError, ValueError):
        blockers.append("恢复演练目录不存在或无法解析")
    if restore_drill.get("files_verified", 0) <= 0:
        blockers.append("恢复演练没有验证任何文件")
    if source and str(restore_drill.get("source", "")) != source:
        blockers.append("恢复演练报告对应的源目录与本次迁移源不一致")

    evidence_complete = not blockers
    eligible = evidence_complete and reviewed_by_user is True
    return {
        "schema": "cdrivemaster.source-release-review.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": (
            "ELIGIBLE_FOR_SEPARATE_RELEASE_TRANSACTION"
            if eligible else
            "EVIDENCE_COMPLETE_AWAITING_USER_REVIEW"
            if evidence_complete else
            "BLOCKED_MISSING_OR_FAILED_EVIDENCE"
        ),
        "source": source,
        "staging_directory": target,
        "evidence_complete": evidence_complete,
        "reviewed_by_user": bool(reviewed_by_user),
        "eligible_for_separate_release_transaction": eligible,
        "blockers": blockers,
        "source_deleted": False,
        "deletion_authorized": False,
        "path_switched": False,
        "notice": (
            "本报告仅整理迁移副本、应用健康和恢复演练证据。即使审查合格，也不授权删除源数据、"
            "不切换应用路径；真正释放源目录必须由独立事务再次确认，并完成 Windows 真机验证。"
        ),
    }
