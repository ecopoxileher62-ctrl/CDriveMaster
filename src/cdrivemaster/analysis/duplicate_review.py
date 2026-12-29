from __future__ import annotations
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path

REPORT_SCHEMA = "cdrivemaster.duplicate-report.v1"
PLAN_SCHEMA = "cdrivemaster.duplicate-keeper-review.v1"

_PROTECTED_SEGMENTS = {
    "windows", "program files", "program files (x86)", "programdata",
    "appdata", "onedrive", "system volume information", "$recycle.bin",
    "winsxs", "windowsapps",
}
_PROTECTED_NAMES = {
    "ntuser.dat", "pagefile.sys", "swapfile.sys", "hiberfil.sys",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _protected_reason(path: Path) -> str | None:
    parts = [x.casefold() for x in path.parts]
    if path.name.casefold() in _PROTECTED_NAMES:
        return "系统关键文件"
    if any(x in _PROTECTED_SEGMENTS for x in parts):
        return "系统目录、应用配置或云同步目录"
    return None


def build_duplicate_keeper_review(report: dict, group_index: int, keeper_index: int) -> dict:
    """Create a non-executable review plan for one exact-hash duplicate group."""
    if report.get("schema") != REPORT_SCHEMA or not report.get("read_only"):
        raise ValueError("重复文件报告格式不正确")
    if report.get("truncated"):
        raise RuntimeError("查重报告不完整，不能生成保留方案")
    groups = report.get("duplicate_groups") or []
    if group_index < 0 or group_index >= len(groups):
        raise IndexError("重复组编号无效")
    group = groups[group_index]
    files = group.get("files") or []
    if len(files) < 2 or group.get("file_count") != len(files):
        raise ValueError("重复组文件数量不一致")
    if keeper_index < 0 or keeper_index >= len(files):
        raise IndexError("保留文件编号无效")
    digest = str(group.get("sha256", "")).casefold()
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("SHA-256 摘要无效")
    size = int(group.get("size_each_bytes", -1))
    if size < 0:
        raise ValueError("文件大小无效")

    verified = []
    blocked = []
    for index, row in enumerate(files):
        path = Path(str(row.get("path", ""))).resolve(strict=True)
        if not path.is_file() or path.is_symlink():
            raise RuntimeError(f"文件已不存在或类型变化：{path}")
        st = path.stat(follow_symlinks=False)
        if int(st.st_size) != size or int(st.st_mtime_ns) != int(row.get("mtime_ns", -1)):
            raise RuntimeError(f"文件元数据已变化，需重新查重：{path}")
        if int(getattr(st, "st_nlink", 1)) > 1:
            blocked.append({"path": str(path), "reason": "存在硬链接，无法确认物理可回收空间"})
        actual_hash = _sha256(path)
        after = path.stat(follow_symlinks=False)
        if int(after.st_size) != size or int(after.st_mtime_ns) != int(row.get("mtime_ns", -1)):
            raise RuntimeError(f"文件在复核哈希期间发生变化：{path}")
        if actual_hash != digest:
            raise RuntimeError(f"文件内容与原重复组摘要不再一致：{path}")
        reason = _protected_reason(path)
        verified.append({
            "index": index, "path": str(path), "size_bytes": size,
            "mtime_ns": int(after.st_mtime_ns), "device": int(getattr(after, "st_dev", 0)),
            "inode": int(getattr(after, "st_ino", 0)), "nlink": int(getattr(after, "st_nlink", 1)),
            "sha256": actual_hash, "protected_reason": reason,
        })
        if reason:
            blocked.append({"path": str(path), "reason": reason})

    keeper = verified[keeper_index]
    candidates = [x for x in verified if x["index"] != keeper_index]
    reviewable = [x for x in candidates if not x["protected_reason"] and x["nlink"] <= 1]
    excluded = [x for x in candidates if x not in reviewable]
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_report_created_at": report.get("created_at"),
        "group_index": group_index,
        "sha256": digest,
        "size_each_bytes": size,
        "verified_copy_count": len(verified),
        "keeper": keeper,
        "review_candidates": reviewable,
        "excluded_candidates": excluded,
        "review_candidate_logical_bytes": sum(x["size_bytes"] for x in reviewable),
        "deletion_authorized": False,
        "execution_enabled": False,
        "permanent_delete_enabled": False,
        "reversible": None,
        "notice": (
            "这是人工保留版本复核清单，不是删除计划。即使内容哈希相同，也需确认文件来源、使用路径、"
            "备份及应用依赖。系统/应用/云同步目录和硬链接文件不列为可复核候选。"
        ),
    }
