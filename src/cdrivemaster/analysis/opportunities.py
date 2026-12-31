from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


@dataclass
class Opportunity:
    title: str
    source: str
    bytes_upper_bound: int | None
    confidence: str
    risk: str
    action: str
    score: float
    evidence: str
    warning: str


def _score(size: int | None, risk: str, confidence: str) -> float:
    # Ranking is a triage heuristic, not a claim of guaranteed reclaim.
    risk_weight = {"低": 1.0, "中": 0.72, "高": 0.35, "极高": 0.0}.get(risk, 0.2)
    confidence_weight = {"高": 1.0, "中": 0.7, "低": 0.35, "未知": 0.1}.get(confidence, 0.1)
    if size is None or size <= 0:
        size_weight = 0.0
    else:
        # Logarithmic scaling prevents a huge but risky item dominating everything.
        import math
        size_weight = min(1.0, math.log2(size / (64 * 1024 * 1024) + 1) / 8)
    return round(100 * risk_weight * confidence_weight * size_weight, 2)


def build_opportunity_report(
    cleanup_preview: dict | None = None,
    hibernation_plan: dict | None = None,
    winsxs_plan: dict | None = None,
    appdata_report: dict | None = None,
    scan_report: dict | None = None,
    limit: int = 20,
) -> dict:
    """
    Consolidate separate evidence into a ranked action shortlist.
    It deliberately does not sum overlapping directory totals or present logical
    candidate bytes as guaranteed reclaimed disk space.
    """
    items: list[Opportunity] = []

    if cleanup_preview:
        # Modern previews carry complete, per-root summaries independent of the
        # bounded file-detail list. Legacy exports retain file-level behavior.
        grouped = "opportunity_groups" in cleanup_preview
        rows = cleanup_preview.get("opportunity_groups" if grouped else "candidates", [])
        for row in rows:
            size = int(row.get("bytes" if grouped else "size_bytes", 0))
            risk_text = str(row.get("risk", "未知"))
            risk = next((r for r in ("极高", "高", "中", "低") if risk_text.startswith(r)), "未知")
            category = str(row.get("category", "候选文件"))
            rule = str(row.get("rule_id", "未知"))
            is_temp = rule.startswith("TEMP-") or "临时文件" in category
            title = ("临时文件复核：" if is_temp else "复核缓存文件：") + category
            if grouped:
                title += f"（{row.get('files', 0):,} 个文件）"
            action = ("进入临时文件专项预览，复核保留期限和占用状态" if is_temp else
                      "关闭对应应用后复核；当前只列候选，不自动删除")
            items.append(Opportunity(
                title=title,
                source=str(row.get("path", "")),
                bytes_upper_bound=size,
                confidence="中",
                risk=risk,
                action=action,
                score=_score(size, risk, "中"),
                evidence=(f"规则 {rule}；目录内已发现候选逻辑大小 {size} bytes" if grouped else
                          f"规则 {rule}；{row.get('reason','')}"),
                warning="逻辑文件大小不等于实际可释放空间；可能被应用重新生成或仍在使用。",
            ))

    if hibernation_plan:
        exists = hibernation_plan.get("hiberfil_exists")
        size = hibernation_plan.get("hiberfil_size_bytes")
        if exists is True and isinstance(size, int) and size > 0:
            items.append(Opportunity(
                title="休眠文件空间管理",
                source=str(hibernation_plan.get("hiberfil", "hiberfil.sys")),
                bytes_upper_bound=size,
                confidence="高",
                risk="中",
                action="确认不需要休眠功能后，才考虑关闭休眠",
                score=_score(size, "中", "高"),
                evidence="来自 hiberfil.sys 实际文件大小",
                warning="关闭休眠会影响休眠功能，快速启动可能受影响；重新开启会重新占用空间。",
            ))

    if winsxs_plan:
        items.append(Opportunity(
            title="Windows 组件存储维护",
            source="Windows component store / DISM",
            bytes_upper_bound=None,
            confidence="未知",
            risk="中",
            action="先运行 DISM 分析；仅在理解更新回退影响后考虑官方组件清理",
            score=0.0,
            evidence="DISM 官方组件存储治理计划；未提供可靠释放量估算",
            warning="不能按 WinSxS 文件夹大小估算可释放量；不直接删除组件文件。",
        ))

    if appdata_report:
        for row in appdata_report.get("findings", []):
            size = int(row.get("bytes", 0))
            items.append(Opportunity(
                title=f"专项分析：{row.get('category', '应用数据')}",
                source=str(row.get("path", "")),
                bytes_upper_bound=None,
                confidence="低",
                risk="高",
                action="继续按应用和数据类型拆分；不整体清理或搬迁",
                score=_score(size, "高", "低"),
                evidence=f"目录逻辑占用 {size} bytes；{row.get('recommendation','')}",
                warning="目录可能与其他统计范围重叠；占用大不等于可清理。",
            ))

    if scan_report:
        for row in scan_report.get("largest_files", []):
            size = int(row.get("size_bytes", 0))
            items.append(Opportunity(
                title="大型文件人工审查",
                source=str(row.get("path", "")),
                bytes_upper_bound=None,
                confidence="低",
                risk="高",
                action="由用户确认是否为旧安装包、归档或可迁移个人文件",
                score=_score(size, "高", "低"),
                evidence=f"扫描器记录的文件大小 {size} bytes",
                warning="大文件可能是重要项目、数据库、虚拟磁盘或系统文件；不会自动处理。",
            ))

    # Deduplicate exact same action source; retain highest score.
    dedup: dict[tuple[str, str], Opportunity] = {}
    for item in items:
        key = (item.source.casefold(), item.title.casefold())
        if key not in dedup or item.score > dedup[key].score:
            dedup[key] = item

    ranked = sorted(dedup.values(), key=lambda x: (x.score, x.bytes_upper_bound or 0), reverse=True)
    return {
        "stage": "G3.4-ranked-space-opportunities",
        "read_only": True,
        "execution_performed": False,
        "ranking_method": "风险 × 证据置信度 × 对数空间权重；仅用于排序",
        "opportunity_count": len(ranked),
        "top_opportunities": [asdict(x) for x in ranked[:max(1, min(limit, 100))]],
        "totals": {
            "guaranteed_reclaim_bytes": 0,
            "candidate_logical_bytes": sum(
                int(x.bytes_upper_bound or 0) for x in ranked if x.title.startswith(("复核缓存文件", "临时文件复核"))
            ),
            "unknown_savings_items": sum(1 for x in ranked if x.bytes_upper_bound is None),
        },
        "notice": (
            "候选逻辑大小不是保证释放量；目录统计可能重叠；系统维护收益未知。"
            "本报告不将不同来源的目录占用简单相加，不执行清理、迁移或系统设置修改。"
        ),
    }
