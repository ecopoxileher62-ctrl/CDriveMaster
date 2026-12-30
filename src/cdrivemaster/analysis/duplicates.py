from __future__ import annotations

import hashlib
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..platform_stat import entry_stat
from ..windows_paths import extended_path, is_dir as path_is_dir, scandir_context, stat_path, strip_extended

SCHEMA = "cdrivemaster.duplicate-report.v1"
DEFAULT_EXTENSIONS = {
    ".exe", ".msi", ".msix", ".zip", ".7z", ".rar", ".iso",
    ".img", ".dmg", ".cab", ".tar", ".gz", ".bz2", ".xz",
    ".pdf", ".docx", ".xlsx", ".pptx", ".mp4", ".mov", ".mkv",
    ".jpg", ".jpeg", ".png", ".webp",
}
REPARSE = 0x0400


def _is_reparse(entry, st) -> bool:
    return entry.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def _hash_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(extended_path(path), "rb") as stream:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def find_exact_duplicates(
    roots: list[str | Path],
    extensions: set[str] | None = None,
    min_size_bytes: int = 1024 * 1024,
    max_files: int = 100_000,
    max_total_hash_bytes: int = 200 * 1024**3,
    chunk_size: int = 1024 * 1024,
) -> dict:
    """
    Read-only exact duplicate discovery. No files are moved, renamed or deleted.
    Hashing is restricted to same-size candidate groups to avoid unnecessary I/O.
    """
    if not roots:
        raise ValueError("至少选择一个扫描目录")
    if min_size_bytes < 0 or max_files < 1 or max_total_hash_bytes < 1:
        raise ValueError("扫描限制参数无效")

    allowed = {x.casefold() if x.startswith(".") else "." + x.casefold()
               for x in (extensions or DEFAULT_EXTENSIONS)}
    normalized_roots = []
    for raw in roots:
        try:
            p = Path(raw).resolve(strict=True)
        except OSError:
            # Paths beyond MAX_PATH cannot be resolved by the plain API.
            p = Path(raw)
        if not path_is_dir(p):
            raise ValueError(f"扫描路径不是目录：{raw}")
        normalized_roots.append(p)

    issues = []
    skipped_reparse = 0
    truncated = False
    candidates_by_size: dict[int, list[dict]] = defaultdict(list)
    seen_paths = set()
    scanned_files = 0
    stack = list(normalized_roots)

    while stack:
        current = stack.pop()
        try:
            with scandir_context(current, scanner=os.scandir) as entries:
                for entry in entries:
                    try:
                        st = entry_stat(entry, follow_symlinks=False)
                        if _is_reparse(entry, st):
                            skipped_reparse += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        try:
                            path = Path(entry.path).resolve(strict=True)
                        except OSError:
                            # Paths beyond MAX_PATH cannot be resolved by the
                            # plain API; keep the readable path instead.
                            path = Path(entry.path)
                        key = str(path).casefold()
                        if key in seen_paths:
                            continue
                        seen_paths.add(key)
                        if path.suffix.casefold() not in allowed:
                            continue
                        size = int(st.st_size)
                        if size < min_size_bytes:
                            continue
                        scanned_files += 1
                        candidates_by_size[size].append({
                            "path": str(path),
                            "size_bytes": size,
                            "mtime_ns": int(st.st_mtime_ns),
                            "device": int(getattr(st, "st_dev", 0)),
                            "inode": int(getattr(st, "st_ino", 0)),
                            "nlink": int(getattr(st, "st_nlink", 1)),
                        })
                        if scanned_files >= max_files:
                            truncated = True
                            stack.clear()
                            break
                    except OSError as exc:
                        issues.append({"path": entry.path, "error": repr(exc)})
        except OSError as exc:
            issues.append({"path": str(current), "error": repr(exc)})

    duplicate_groups = []
    bytes_hashed = 0
    hash_errors = []
    for size, rows in candidates_by_size.items():
        if len(rows) < 2:
            continue
        # Group hardlinks by file identity first: they are not duplicate disk usage.
        physical_groups = defaultdict(list)
        for row in rows:
            identity = (row["device"], row["inode"])
            if identity != (0, 0):
                physical_groups[identity].append(row)
            else:
                physical_groups[("path", row["path"])].append(row)

        unique_physical = []
        for identity, aliases in physical_groups.items():
            unique_physical.append(aliases[0])

        if len(unique_physical) < 2:
            continue
        # Preflight hash budget for this size group. Never partially hash a group.
        group_cost = size * len(unique_physical)
        if bytes_hashed + group_cost > max_total_hash_bytes:
            truncated = True
            continue

        by_hash = defaultdict(list)
        for row in unique_physical:
            path = Path(row["path"])
            try:
                current = stat_path(path, follow_symlinks=False)
                if (int(current.st_size) != row["size_bytes"]
                    or int(current.st_mtime_ns) != row["mtime_ns"]):
                    raise RuntimeError("文件在扫描后发生变化")
                digest = _hash_file(path, chunk_size=chunk_size)
                after = stat_path(path, follow_symlinks=False)
                if (int(after.st_size) != row["size_bytes"]
                    or int(after.st_mtime_ns) != row["mtime_ns"]):
                    raise RuntimeError("哈希期间文件发生变化")
                by_hash[digest].append(row)
                bytes_hashed += size
            except Exception as exc:
                hash_errors.append({"path": str(path), "error": repr(exc)})

        for digest, matches in by_hash.items():
            if len(matches) < 2:
                continue
            ordered = sorted(matches, key=lambda x: x["path"].casefold())
            # Keep one copy; theoretical reclaim is the sizes of other physical copies.
            reclaim_upper = size * (len(ordered) - 1)
            duplicate_groups.append({
                "sha256": digest,
                "size_each_bytes": size,
                "file_count": len(ordered),
                "theoretical_reclaim_upper_bytes": reclaim_upper,
                "files": ordered,
                "deletion_authorized": False,
                "recommendation": "人工确认保留版本、来源及备份后，才能进入单独清理审批；本报告不授权删除。",
            })

    duplicate_groups.sort(key=lambda x: x["theoretical_reclaim_upper_bytes"], reverse=True)
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "roots": [str(x) for x in normalized_roots],
        "read_only": True,
        "execution_performed": False,
        "deletion_authorized": False,
        "scanned_candidate_files": scanned_files,
        "candidate_size_groups": len(candidates_by_size),
        "bytes_hashed": bytes_hashed,
        "duplicate_group_count": len(duplicate_groups),
        "theoretical_reclaim_upper_bytes": sum(
            x["theoretical_reclaim_upper_bytes"] for x in duplicate_groups
        ),
        "duplicate_groups": duplicate_groups,
        "skipped_reparse_points": skipped_reparse,
        "truncated": truncated,
        "issues": issues[:1000],
        "hash_errors": hash_errors[:1000],
        "notes": [
            "只有 SHA-256 完全一致且文件大小一致才归为内容重复。",
            "硬链接别名不会被计为可回收副本，因为它们通常共享同一数据区。",
            "理论可回收上限不是实际释放承诺；系统保护、占用、快照、权限和备份可能影响结果。",
            "扫描只读取文件内容用于哈希，不修改文件；大文件哈希可能产生磁盘 I/O。",
            "默认只扫描指定目录及安装包/归档/常见媒体文档扩展名，不全盘自动删除。",
        ],
    }
