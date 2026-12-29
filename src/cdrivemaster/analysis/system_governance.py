from __future__ import annotations

from .hibernation import HIBERNATION_MODES


def build_system_governance_advice(report: dict) -> dict:
    """Create conservative, evidence-backed system-space advice; never equate protected usage with reclaimable space."""
    items = []
    hiber = report.get("hiberfil", {})
    hiber_size = hiber.get("size_bytes")
    if hiber.get("status") == "FOUND" and isinstance(hiber_size, int) and hiber_size > 0:
        items.append({
            "id": "hibernation",
            "title": "评估休眠文件模式",
            "evidence": f"检测到 hiberfil.sys，文件大小 {hiber_size} 字节",
            "space_estimate_bytes": hiber_size,
            "estimate_type": "UPPER_BOUND_NOT_GUARANTEED",
            "risk": "中",
            "priority": 80,
            "action": "可比较完整休眠、精简休眠或关闭休眠；关闭会失去休眠并可能影响快速启动。",
            "requires_confirmation": True,
            "automatically_executable": False,
        })
    elif hiber.get("status") == "NOT_FOUND":
        items.append({
            "id": "hibernation", "title": "休眠文件",
            "evidence": "未发现 hiberfil.sys", "space_estimate_bytes": 0,
            "estimate_type": "MEASURED_ZERO", "risk": "低", "priority": 10,
            "action": "当前没有可通过休眠文件释放的空间。",
            "requires_confirmation": False, "automatically_executable": False,
        })

    pagefile = report.get("pagefile", {})
    if pagefile.get("status") == "SUCCEEDED":
        allocated = pagefile.get("total_allocated_mb")
        entries = pagefile.get("entries", [])
        locations = "、".join(x.get("name", "") for x in entries if x.get("name"))
        items.append({
            "id": "pagefile", "title": "虚拟内存",
            "evidence": f"当前已分配 {allocated if allocated is not None else '未知'} MB；{locations or '位置未知'}",
            "space_estimate_bytes": 0,
            "estimate_type": "NOT_RECLAIMABLE_BY_DEFAULT",
            "risk": "高", "priority": 30,
            "action": "默认保留 Windows 管理策略；仅在确有需要且有其他磁盘空间时评估迁移，不建议为瘦身直接关闭或缩小。",
            "requires_confirmation": True, "automatically_executable": False,
        })

    shadow = report.get("shadow_storage", {})
    parsed = [x for x in shadow.get("entries", []) if x.get("parsed")]
    if parsed:
        used = sum(int(x.get("used_bytes") or 0) for x in parsed)
        maximum = sum(int(x.get("maximum_bytes") or 0) for x in parsed)
        items.append({
            "id": "vss", "title": "系统还原 / 卷影副本",
            "evidence": f"已用 {used} 字节；配额上限 {maximum} 字节",
            "space_estimate_bytes": 0,
            "estimate_type": "PROTECTED_NOT_RECLAIMABLE",
            "risk": "高", "priority": 20,
            "action": "当前不建议清理或缩减配额；减少配额可能使 Windows 删除旧快照。先确认恢复点和备份策略。",
            "requires_confirmation": True, "automatically_executable": False,
        })
    elif shadow.get("parse_status") in {"PARTIAL", "UNPARSED"}:
        items.append({
            "id": "vss", "title": "系统还原 / 卷影副本",
            "evidence": "系统输出未能完整解析，空间数据未知",
            "space_estimate_bytes": None,
            "estimate_type": "UNKNOWN",
            "risk": "高", "priority": 15,
            "action": "保留现状；先解决系统语言/输出解析兼容性，不根据不完整数据清理。",
            "requires_confirmation": False, "automatically_executable": False,
        })

    points = report.get("restore_points", {})
    if points.get("status") == "SUCCEEDED":
        count = len(points.get("entries", []))
        items.append({
            "id": "restore_points", "title": "系统还原点",
            "evidence": f"检测到 {count} 个还原点",
            "space_estimate_bytes": 0,
            "estimate_type": "PROTECTED_NOT_RECLAIMABLE",
            "risk": "高", "priority": 25,
            "action": "不自动删除。若需管理旧还原点，必须先确认最近可用恢复点和外部备份。",
            "requires_confirmation": True, "automatically_executable": False,
        })

    winre = report.get("winre", {})
    health = winre.get("health", "UNKNOWN")
    items.append({
        "id": "winre", "title": "Windows 恢复环境",
        "evidence": f"状态 {health}；恢复分区 {winre.get('recovery_partition_count', 0)} 个",
        "space_estimate_bytes": 0,
        "estimate_type": "PROTECTED_NOT_RECLAIMABLE",
        "risk": "极高", "priority": 100,
        "action": "恢复映像与恢复分区必须保留；仅在健康状态异常时进行修复诊断，不作为瘦身对象。",
        "requires_confirmation": False, "automatically_executable": False,
    })

    items.sort(key=lambda x: (-x["priority"], x["title"]))
    known_upper_bounds = [
        x["space_estimate_bytes"] for x in items
        if x["estimate_type"] == "UPPER_BOUND_NOT_GUARANTEED"
        and isinstance(x["space_estimate_bytes"], int)
    ]
    return {
        "schema": "cdrivemaster.system-governance-advice.v1",
        "items": items,
        "candidate_upper_bound_bytes": sum(known_upper_bounds),
        "guaranteed_reclaimable_bytes": 0,
        "automatically_executable_count": 0,
        "notice": "系统文件的占用不等于可安全释放空间。估算上限不作释放承诺；所有系统级变更需用户单独确认。恢复分区、恢复映像、分页文件和还原快照默认受保护。",
    }
