from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

PACKAGE_SUFFIXES = {
    ".exe", ".msi", ".msix", ".appx", ".appxbundle", ".iso",
    ".zip", ".7z", ".rar", ".cab", ".tar", ".gz", ".xz",
}
DEFAULT_ROOT_NAMES = ("Downloads", "Desktop")
MAX_ENTRIES_DEFAULT = 250_000


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return True
    attrs = int(getattr(st, "st_file_attributes", 0))
    return path.is_symlink() or bool(attrs & 0x400)


def discover_package_roots(home: str | Path | None = None) -> list[dict]:
    home_path = Path(home or Path.home())
    roots = []
    for name in DEFAULT_ROOT_NAMES:
        candidate = home_path / name
        if candidate.exists() and candidate.is_dir() and not _is_reparse(candidate):
            roots.append({"label": name, "path": str(candidate)})
    return roots


def build_package_inventory(
    roots: list[dict] | None = None,
    *,
    max_entries: int = MAX_ENTRIES_DEFAULT,
    min_size_bytes: int = 1,
) -> dict:
    """Read-only inventory of installers and archives in user-selected roots."""
    if max_entries < 1:
        raise ValueError("max_entries 必须大于 0")
    if min_size_bytes < 0:
        raise ValueError("min_size_bytes 不能小于 0")
    roots = discover_package_roots() if roots is None else roots
    rows, root_reports = [], []
    errors = visited = 0
    truncated = False
    for root_info in roots:
        root = Path(root_info["path"])
        label = str(root_info.get("label") or root.name)
        if not root.exists():
            root_reports.append({"label": label, "path": str(root), "status": "NOT_FOUND"})
            continue
        if not root.is_dir() or _is_reparse(root):
            errors += 1
            root_reports.append({"label": label, "path": str(root), "status": "BLOCKED"})
            continue
        local_count = 0
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        visited += 1
                        if visited > max_entries:
                            truncated = True
                            break
                        try:
                            p = Path(entry.path)
                            if entry.is_symlink():
                                errors += 1
                                continue
                            st = entry.stat(follow_symlinks=False)
                            if int(getattr(st, "st_file_attributes", 0)) & 0x400:
                                errors += 1
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(p)
                            elif entry.is_file(follow_symlinks=False):
                                suffix = p.suffix.casefold()
                                if suffix not in PACKAGE_SUFFIXES or int(st.st_size) < min_size_bytes:
                                    continue
                                rows.append({
                                    "path": str(p),
                                    "root_label": label,
                                    "name": p.name,
                                    "suffix": suffix,
                                    "size_bytes": int(st.st_size),
                                    "modified_at": datetime.fromtimestamp(
                                        st.st_mtime, timezone.utc
                                    ).isoformat(),
                                    "age_days": max(
                                        0, int((datetime.now(timezone.utc).timestamp() - st.st_mtime) // 86400)
                                    ),
                                    "signature_status": "NOT_CHECKED",
                                    "unique_copy_status": "UNKNOWN",
                                    "safe_to_delete": False,
                                    "migration_authorized": False,
                                })
                                local_count += 1
                        except OSError:
                            errors += 1
                if truncated:
                    break
            except OSError:
                errors += 1
            if truncated:
                break
        root_reports.append({
            "label": label, "path": str(root),
            "status": "INCOMPLETE" if truncated or errors else "SCANNED",
            "package_count": local_count,
        })
        if truncated:
            break
    rows.sort(key=lambda x: (x["size_bytes"], x["path"].casefold()), reverse=True)
    return {
        "schema": "cdrivemaster.package-inventory.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "roots": root_reports,
        "packages": rows,
        "package_count": len(rows),
        "logical_bytes": sum(x["size_bytes"] for x in rows),
        "errors": errors,
        "visited_entries": visited,
        "truncated": truncated,
        "read_only": True,
        "execution_performed": False,
        "deletion_enabled": False,
        "verified_reclaim_bytes": 0,
        "notice": (
            "安装包和压缩包可能是唯一安装介质、驱动/固件包或备份。"
            "年龄、扩展名和大小不能证明文件无用；签名与唯一副本状态尚未检查。"
            "本报告不授权删除或迁移。"
        ),
    }
