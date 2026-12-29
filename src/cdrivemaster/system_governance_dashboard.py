"""Compact, evidence-based system governance dashboard summaries."""
from __future__ import annotations

from datetime import datetime, timezone

DASHBOARD_SCHEMA = "cdrivemaster.system-governance-dashboard.v1"

PROTECTED = {
    "系统还原/卷影副本空间": "恢复保护：不要为了腾空间直接清空旧快照；先核对还原点和备份。",
    "系统还原点": "恢复保护：保留最近可用还原点；还原点不能替代个人文件备份。",
    "卷影副本": "恢复保护：删除会损失历史版本；未经确认不得清理。",
    "Windows 恢复环境 WinRE": "关键恢复组件：保留 WinRE 与恢复分区，不得将其作为普通垃圾清理。",
    "虚拟内存 pagefile.sys": "系统稳定性：迁移前核实崩溃转储、目标盘可靠性和重启后生效状态。",
    "虚拟内存管理策略": "系统稳定性：保留 Windows 自动管理作为安全默认；手动调整前评估内存峰值和崩溃转储。",
    "休眠文件 hiberfil.sys": "可选系统功能：关闭前确认不再需要休眠/快速启动，并明确可能影响。",
}


def build_system_governance_dashboard(report: dict, advice: dict | None = None) -> dict:
    """Summarize current read-only system storage evidence; never execute changes."""
    report = report or {}
    advice = advice or {}
    components = [
        ("休眠文件", report.get("hiberfil", {})),
        ("虚拟内存", report.get("pagefile", {})),
        ("虚拟内存管理策略", report.get("pagefile_settings", {})),
        ("系统还原空间", report.get("shadow_storage", {})),
        ("系统还原点", report.get("restore_points", {})),
        ("卷影副本", report.get("shadow_copies", {})),
        ("Windows 恢复环境", report.get("winre", {})),
    ]
    healthy_tokens = {"OK", "AVAILABLE", "ENABLED", "SUCCEEDED", "HEALTHY", "SUPPORTED"}
    blocked_tokens = {"FAILED", "TIMEOUT", "LAUNCH_FAILED", "PARSE_FAILED", "UNSUPPORTED_PLATFORM", "ERROR"}
    rows = []
    unknown_count = blocked_count = protected_count = 0
    for title, item in components:
        item = item or {}
        status = str(item.get("health") or item.get("status") or item.get("parse_status") or "UNKNOWN").upper()
        if status in blocked_tokens or status == "UNKNOWN":
            severity = "NEEDS_CHECK"
            blocked_count += 1
            action = "检测结果不足，先修复检测条件或人工核实；不据此执行清理。"
        elif status in healthy_tokens or status in {"ACTIVE", "INACTIVE", "PRESENT", "NOT_PRESENT", "DISABLED"}:
            severity = "INFO"
            action = "已取得状态证据；按功能需要决定是否保持现状。"
        else:
            severity = "REVIEW"
            unknown_count += 1
            action = "状态需结合明细核对；暂不执行系统修改。"
        protected_note = None
        for key, note in PROTECTED.items():
            if key in title or (key == "Windows 恢复环境 WinRE" and "恢复环境" in title):
                protected_note = note
                protected_count += 1
                break
        if protected_note:
            action = protected_note
        rows.append({
            "component": title,
            "status": status,
            "severity": severity,
            "action": action,
            "protected": bool(protected_note),
            "evidence": item,
        })

    guaranteed = int(advice.get("guaranteed_reclaimable_bytes", 0) or 0)
    upper = int(advice.get("candidate_upper_bound_bytes", 0) or 0)
    if blocked_count:
        headline = f"{blocked_count} 项系统状态无法可靠确认，先检查诊断结果"
        priority = "CHECK_DIAGNOSTICS"
    elif unknown_count:
        headline = f"{unknown_count} 项系统状态需要人工复核"
        priority = "MANUAL_REVIEW"
    elif guaranteed > 0:
        headline = "系统治理诊断完成；存在有证据支持的可回收候选"
        priority = "REVIEW_RECLAIMABLE_CANDIDATES"
    else:
        headline = "系统治理诊断完成；当前没有可保证释放的系统空间"
        priority = "PRESERVE_SYSTEM_STATE"

    return {
        "schema": DASHBOARD_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "headline": headline,
        "priority": priority,
        "components": rows,
        "counts": {
            "components_checked": len(rows),
            "needs_check": blocked_count,
            "manual_review": unknown_count,
            "protected_components": protected_count,
        },
        "guaranteed_reclaimable_bytes": guaranteed,
        "candidate_upper_bound_bytes": upper,
        "space_estimate_notice": "保证释放量仅采用有证据支持的值；理论上限不是承诺，受保护系统组件不计入安全释放量。",
        "notice": "只读系统治理摘要，不修改 Windows 设置、不删除恢复组件、不调整分页文件或休眠。",
    }
