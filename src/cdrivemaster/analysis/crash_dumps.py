from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_RELATIVE_TARGETS = (
    ("Windows memory dump", "MEMORY.DMP", "SYSTEM_DUMP"),
    ("Windows minidumps", "Minidump", "SYSTEM_MINIDUMP"),
    ("Windows LiveKernelReports", "LiveKernelReports", "LIVE_KERNEL_REPORT"),
    ("Windows Error Reporting queue", r"System32\config\systemprofile\AppData\Local\Microsoft\Windows\WER\ReportQueue", "WER_QUEUE"),
    ("Windows Error Reporting archive", r"System32\config\systemprofile\AppData\Local\Microsoft\Windows\WER\ReportArchive", "WER_ARCHIVE"),
)


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return True
    attrs = int(getattr(st, "st_file_attributes", 0))
    return path.is_symlink() or bool(attrs & 0x400)


def _walk_files(root: Path, *, max_entries: int) -> dict:
    rows, errors, visited, truncated = [], 0, 0, False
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
                            rows.append({
                                "path": str(p),
                                "size_bytes": int(st.st_size),
                                "mtime_epoch": float(st.st_mtime),
                            })
                    except OSError:
                        errors += 1
                if truncated:
                    break
        except OSError:
            errors += 1
        if truncated:
            break
    return {"files": rows, "errors": errors, "visited_entries": visited, "truncated": truncated}


def build_crash_dump_report(
    windows_root: str | Path | None = None,
    *,
    max_entries_per_target: int = 100_000,
) -> dict:
    """Read-only inventory of common Windows crash-dump and WER report locations."""
    root = Path(windows_root or os.environ.get("WINDIR", r"C:\Windows"))
    targets = []
    total_files = total_bytes = total_errors = 0
    any_truncated = False
    for label, relative, category in DEFAULT_RELATIVE_TARGETS:
        target = root / relative
        if not target.exists():
            targets.append({
                "label": label, "category": category, "path": str(target),
                "status": "NOT_FOUND", "file_count": 0, "logical_bytes": 0,
                "files": [], "errors": 0, "truncated": False,
            })
            continue
        if _is_reparse(target):
            targets.append({
                "label": label, "category": category, "path": str(target),
                "status": "REPARSE_POINT_BLOCKED", "file_count": 0,
                "logical_bytes": 0, "files": [], "errors": 1, "truncated": False,
            })
            total_errors += 1
            continue
        if target.is_file():
            try:
                st = target.stat(follow_symlinks=False)
                files = [{"path": str(target), "size_bytes": int(st.st_size),
                          "mtime_epoch": float(st.st_mtime)}]
                scan = {"files": files, "errors": 0, "truncated": False}
            except OSError:
                scan = {"files": [], "errors": 1, "truncated": False}
        elif target.is_dir():
            scan = _walk_files(target, max_entries=max_entries_per_target)
        else:
            scan = {"files": [], "errors": 1, "truncated": False}
        logical = sum(x["size_bytes"] for x in scan["files"])
        status = "ACCESSIBLE" if not scan["errors"] and not scan["truncated"] else "INCOMPLETE"
        targets.append({
            "label": label, "category": category, "path": str(target),
            "status": status, "file_count": len(scan["files"]),
            "logical_bytes": logical, "files": scan["files"],
            "errors": scan["errors"], "truncated": scan["truncated"],
        })
        total_files += len(scan["files"])
        total_bytes += logical
        total_errors += scan["errors"]
        any_truncated = any_truncated or scan["truncated"]

    return {
        "schema": "cdrivemaster.crash-dump-inventory.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "windows_root": str(root),
        "targets": targets,
        "total_file_count": total_files,
        "total_logical_bytes": total_bytes,
        "error_count": total_errors,
        "truncated": any_truncated,
        "read_only": True,
        "execution_performed": False,
        "cleanup_enabled": False,
        "verified_reclaim_bytes": 0,
        "notice": (
            "仅枚举常见转储和 WER 报告文件；逻辑大小不代表可安全删除或真实可回收空间。"
            "转储可能用于诊断蓝屏、驱动和硬件故障；本版本不提供删除按钮。"
        ),
    }
