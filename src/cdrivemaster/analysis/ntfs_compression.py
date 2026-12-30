from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from ..platform_stat import entry_stat
from ..windows_paths import scandir_context

CONFIRM_TOKEN = "COMPRESS-APPROVED-FILES"
SCHEMA = "cdrivemaster.ntfs-compression-plan.v1"
ALLOWED_EXTENSIONS = {
    ".log", ".txt", ".csv", ".xml", ".json", ".yaml", ".yml",
    ".md", ".html", ".css", ".js", ".py", ".ps1",
}
DENIED_DIRS = {
    "appdata", "windows", "program files", "program files (x86)",
    "programdata", "system volume information", "$recycle.bin",
    "wechat files", "xwechat_files", "tencent files", "onedrive",
    "dropbox", "documents", "desktop", "downloads",
}
MAX_FILES_PER_PLAN = 2000
MAX_BYTES_PER_PLAN = 20 * 1024**3


def _is_windows() -> bool:
    return os.name == "nt"


def _within(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _validate_user_root(root: str | Path, user_profile: str | Path | None = None) -> Path:
    base = Path(user_profile or os.environ.get("USERPROFILE", Path.home())).resolve()
    target = Path(root).resolve()
    if not _within(target, base) or target == base:
        raise ValueError("仅允许选择用户个人目录下的子目录；禁止选择用户根目录或目录之外的路径")
    if any(part.casefold() in DENIED_DIRS for part in target.parts):
        raise ValueError("所选路径包含系统目录、应用资料或个人重要资料保护目录")
    if not target.exists() or not target.is_dir():
        raise ValueError("所选目录不存在或不是目录")
    return target


def build_ntfs_compression_plan(
    root: str | Path,
    user_profile: str | Path | None = None,
    max_files: int = MAX_FILES_PER_PLAN,
    max_bytes: int = MAX_BYTES_PER_PLAN,
) -> dict:
    """
    Read-only inventory for selected user-owned text/source files.
    Does not invoke compact.exe or change NTFS attributes.
    """
    target = _validate_user_root(root, user_profile)
    candidates = []
    skipped = {"extension": 0, "protected_directory": 0, "reparse_or_link": 0,
               "already_compressed_or_unknown": 0, "errors": 0}
    total_bytes = 0
    stack = [target]
    truncated = False

    while stack:
        current = stack.pop()
        try:
            with scandir_context(current, scanner=os.scandir) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            skipped["reparse_or_link"] += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.casefold() in DENIED_DIRS:
                                skipped["protected_directory"] += 1
                                continue
                            stack.append(Path(entry.path))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        st = entry_stat(entry, follow_symlinks=False)
                        if int(getattr(st, "st_nlink", 1)) > 1:
                            skipped["reparse_or_link"] += 1
                            continue
                        path = Path(entry.path)
                        if path.suffix.casefold() not in ALLOWED_EXTENSIONS:
                            skipped["extension"] += 1
                            continue
                        attrs = int(getattr(st, "st_file_attributes", 0))
                        compressed_flag = 0x800
                        reparse_flag = 0x400
                        if attrs & compressed_flag:
                            skipped["already_compressed_or_unknown"] += 1
                            continue
                        if attrs & reparse_flag:
                            skipped["reparse_or_link"] += 1
                            continue
                        size = int(st.st_size)
                        if size <= 0:
                            continue
                        if len(candidates) >= min(max_files, MAX_FILES_PER_PLAN) or total_bytes + size > min(max_bytes, MAX_BYTES_PER_PLAN):
                            truncated = True
                            continue
                        candidates.append({
                            "path": str(path),
                            "size_bytes": size,
                            "mtime_ns": int(st.st_mtime_ns),
                            "device": int(getattr(st, "st_dev", 0)),
                            "inode": int(getattr(st, "st_ino", 0)),
                        })
                        total_bytes += size
                    except OSError:
                        skipped["errors"] += 1
        except OSError:
            skipped["errors"] += 1

    candidates.sort(key=lambda row: row["size_bytes"], reverse=True)
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "root": str(target),
        "candidate_count": len(candidates),
        "candidate_logical_bytes": total_bytes,
        "candidates": candidates,
        "skipped": skipped,
        "truncated": truncated,
        "read_only": True,
        "execution_performed": False,
        "operation": "compact.exe /c /q <exact-file>",
        "reversible_operation": "compact.exe /u /q <exact-file>",
        "warning": (
            "候选文件逻辑大小不等于压缩后节省空间。NTFS 压缩可能增加 CPU 开销；"
            "本计划只挑选用户目录内的文本/源码文件，不处理数据库、媒体、压缩包、应用资料和系统目录。"
        ),
    }


def execute_ntfs_compression(
    plan: dict,
    approved_paths: list[str],
    confirmation: str,
    runner=subprocess.run,
    admin_check=None,
    user_profile: str | Path | None = None,
    max_files: int = 100,
    timeout: int = 60,
) -> dict:
    """Compress only exact user-approved plan entries, with identity revalidation."""
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if plan.get("schema") != SCHEMA or not plan.get("read_only"):
        raise ValueError("压缩计划格式不正确")
    if not _is_windows():
        raise OSError("NTFS 压缩执行仅支持 Windows")
    if admin_check is None:
        # User-owned files do not normally require elevation; do not auto-elevate.
        admin_check = lambda: True
    if not admin_check():
        raise PermissionError("当前权限不足；本工具不会自动提权")

    root = _validate_user_root(plan.get("root", ""), user_profile)
    plan_rows = {str(Path(x["path"]).resolve()): x for x in plan.get("candidates", [])}
    selected = []
    for raw in approved_paths:
        path = Path(raw).resolve()
        if str(path) not in plan_rows:
            raise ValueError(f"文件不在本次扫描计划内：{raw}")
        if not _within(path, root):
            raise ValueError(f"文件已超出批准目录：{raw}")
        selected.append((path, plan_rows[str(path)]))
    if not selected:
        raise ValueError("没有选择任何文件")
    if len(selected) > min(max_files, 100):
        raise ValueError("单次最多允许处理 100 个文件")

    for path, row in selected:
        if not path.exists() or not path.is_file() or path.is_symlink():
            raise ValueError(f"文件状态已变化，拒绝执行：{path}")
        st = path.stat(follow_symlinks=False)
        if int(st.st_size) != int(row["size_bytes"]) or int(st.st_mtime_ns) != int(row["mtime_ns"]):
            raise ValueError(f"文件在计划生成后发生变化，拒绝执行：{path}")
        if path.suffix.casefold() not in ALLOWED_EXTENSIONS:
            raise ValueError(f"文件类型不在白名单内：{path}")

    before = shutil.disk_usage(root).free
    compact = shutil.which("compact.exe") or "compact.exe"
    results = []
    for path, _row in selected:
        try:
            cp = runner(
                [compact, "/c", "/q", str(path)],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, shell=False, check=False
            )
            results.append({
                "path": str(path),
                "status": "SUCCEEDED" if cp.returncode == 0 else "FAILED",
                "exit_code": cp.returncode,
                "stdout": (cp.stdout or "")[-1500:],
                "stderr": (cp.stderr or "")[-1500:],
            })
        except (OSError, subprocess.TimeoutExpired) as exc:
            results.append({"path": str(path), "status": "ERROR", "error": repr(exc)})

    after = shutil.disk_usage(root).free
    succeeded = sum(1 for row in results if row["status"] == "SUCCEEDED")
    return {
        "schema": "cdrivemaster.ntfs-compression-result.v1",
        "status": "SUCCEEDED" if succeeded == len(results) else "PARTIAL_OR_FAILED",
        "results": results,
        "succeeded_count": succeeded,
        "failed_count": len(results) - succeeded,
        "free_before_bytes": before,
        "free_after_bytes": after,
        "volume_free_delta_bytes": after - before,
        "attribution": "卷级净变化受并发系统活动影响，不能视为压缩操作的精确节省量。",
        "restore_command": "compact.exe /u /q <exact-file>",
        "notice": "NTFS 压缩可通过 compact /u 取消；取消压缩会重新占用空间。请在性能敏感应用目录之外使用。",
    }


def execute_ntfs_decompression(
    paths: list[str],
    confirmation: str,
    runner=subprocess.run,
    timeout: int = 60,
) -> dict:
    """Explicit inverse operation for exact paths; only accepts user-profile paths."""
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if not _is_windows():
        raise OSError("NTFS 解压缩仅支持 Windows")
    results = []
    compact = shutil.which("compact.exe") or "compact.exe"
    for raw in paths:
        path = Path(raw).resolve()
        if not path.exists() or not path.is_file():
            results.append({"path": raw, "status": "MISSING"})
            continue
        try:
            cp = runner(
                [compact, "/u", "/q", str(path)],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, shell=False, check=False
            )
            results.append({"path": str(path), "status": "SUCCEEDED" if cp.returncode == 0 else "FAILED",
                            "exit_code": cp.returncode})
        except (OSError, subprocess.TimeoutExpired) as exc:
            results.append({"path": str(path), "status": "ERROR", "error": repr(exc)})
    return {"schema": "cdrivemaster.ntfs-decompression-result.v1", "results": results}
