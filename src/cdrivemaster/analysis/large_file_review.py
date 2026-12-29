from __future__ import annotations

from datetime import datetime, timezone
from pathlib import PureWindowsPath


SYSTEM_PARTS = {
    "windows", "system32", "syswow64", "winsxs", "installer",
    "program files", "program files (x86)", "programdata",
}
PERSONAL_PARTS = {
    "desktop", "documents", "downloads", "pictures", "videos", "music",
}
HIGH_RISK_SUFFIXES = {
    ".vhd", ".vhdx", ".vmdk", ".vdi", ".qcow2", ".pst", ".ost",
    ".edb", ".db", ".sqlite", ".sqlite3", ".bak", ".backup",
}
PACKAGE_SUFFIXES = {
    ".exe", ".msi", ".msix", ".iso", ".zip", ".7z", ".rar",
    ".cab", ".tar", ".gz", ".xz",
}
MEDIA_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".wav", ".mp3", ".flac"}
DOCUMENT_SUFFIXES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}


def _parts(path: str) -> tuple[str, ...]:
    normalized = str(path).replace("/", "\\")
    return tuple(part.casefold() for part in PureWindowsPath(normalized).parts)


def classify_large_file(row: dict, now: datetime | None = None) -> dict:
    """Classify large files for human review only; never infers that a file is junk."""
    path = str(row.get("path", ""))
    parts = _parts(path)
    name = PureWindowsPath(path.replace("/", "\\")).name
    suffix = PureWindowsPath(name).suffix.casefold()
    lower = path.casefold().replace("/", "\\")
    size = max(0, int(row.get("size_bytes", 0) or 0))

    if any(part in SYSTEM_PARTS for part in parts):
        group, risk, action = (
            "系统/软件受保护文件", "极高",
            "禁止在本工具中删除或搬迁；如需维护，只能使用 Windows 或软件官方维护机制。",
        )
    elif suffix in HIGH_RISK_SUFFIXES:
        group, risk, action = (
            "数据库/虚拟磁盘/备份", "极高",
            "可能包含完整系统、虚拟机、邮件或业务数据；先确认所有者、挂载状态和独立备份。",
        )
    elif any(part in PERSONAL_PARTS for part in parts):
        group, risk, action = (
            "个人文件", "高",
            "默认保护。可由用户确认是否归档或迁移；不得按文件名、年龄或大小自动删除。",
        )
    elif suffix in PACKAGE_SUFFIXES:
        group, risk, action = (
            "安装包/压缩归档", "中",
            "核对是否有官方重新下载渠道、是否为唯一副本及是否仍用于安装/恢复；确认备份后再处理。",
        )
    elif suffix in MEDIA_SUFFIXES or suffix in DOCUMENT_SUFFIXES:
        group, risk, action = (
            "媒体/办公资料", "高",
            "属于可能有价值的个人内容；检查内容、项目关联和备份后再考虑迁移，不自动删除。",
        )
    elif "\\appdata\\" in lower or "\\users\\" in lower:
        group, risk, action = (
            "用户/应用数据", "高",
            "先识别具体应用和数据类型；禁止整体删除 AppData 或未知应用目录。",
        )
    else:
        group, risk, action = (
            "未知用途文件", "未知",
            "用途无法可靠判断，保持原样；由用户检查文件来源和所属应用。",
        )

    modified = row.get("modified_at")
    age_days = None
    if modified:
        try:
            stamp = datetime.fromisoformat(str(modified).replace("Z", "+00:00"))
            current = now or datetime.now(timezone.utc)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            age_days = max(0, int((current - stamp).total_seconds() // 86400))
        except (TypeError, ValueError):
            age_days = None

    return {
        "path": path,
        "name": name,
        "suffix": suffix,
        "size_bytes": size,
        "group": group,
        "risk": risk,
        "modified_at": modified,
        "age_days": age_days,
        "action": action,
        "deletion_authorized": False,
        "migration_authorized": False,
        "notice": "大文件只代表占用较大，不代表无用；本结果不授权删除或迁移。",
    }


def build_large_file_review(scan_report: dict | None, limit: int = 100) -> dict:
    scan_report = scan_report or {}
    rows = [
        classify_large_file(row)
        for row in (scan_report.get("largest_files") or [])
    ]
    rows.sort(key=lambda x: (x["size_bytes"], x["path"].casefold()), reverse=True)
    rows = rows[:max(1, min(int(limit), 500))]
    groups: dict[str, dict] = {}
    for row in rows:
        entry = groups.setdefault(row["group"], {"file_count": 0, "logical_bytes": 0})
        entry["file_count"] += 1
        entry["logical_bytes"] += row["size_bytes"]
    return {
        "schema": "cdrivemaster.large-file-review.v1",
        "read_only": True,
        "execution_performed": False,
        "deletion_authorized": False,
        "migration_authorized": False,
        "file_count": len(rows),
        "groups": groups,
        "files": rows,
        "notice": (
            "仅对扫描器记录的最大文件进行用途初筛。年龄、扩展名和目录位置都不能单独证明文件无用；"
            "不执行删除、压缩或迁移。逻辑大小不等于可释放空间。"
        ),
    }
