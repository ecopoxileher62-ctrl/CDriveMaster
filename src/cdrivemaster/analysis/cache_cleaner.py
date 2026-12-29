from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .cleanup_measurement import compare_free_space


CONFIRM_TOKEN = "CLEAN-VERIFIED-CACHE"

_PROCESS_NAMES = {
    "Edge": {"msedge.exe"},
    "Chrome": {"chrome.exe"},
    "Firefox": {"firefox.exe"},
    "Adobe Media Cache Files": {"premiere.exe", "afterfx.exe", "audition.exe", "photoshop.exe"},
    "Adobe Media Cache": {"premiere.exe", "afterfx.exe", "audition.exe", "photoshop.exe"},
}

_ALLOWED_BASENAMES = {
    "Cache", "Code Cache", "GPUCache", "cache2",
    "Media Cache", "Media Cache Files",
}


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _walk_cache_bytes(root: Path) -> tuple[int, int, list[str]]:
    total = 0
    count = 0
    rejected = []
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    try:
                        if entry.is_symlink():
                            rejected.append(str(path))
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if _is_reparse(path):
                                rejected.append(str(path))
                            else:
                                stack.append(path)
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if _is_reparse(path):
                                rejected.append(str(path))
                            else:
                                total += int(st.st_size)
                                count += 1
                        else:
                            rejected.append(str(path))
                    except OSError:
                        rejected.append(str(path))
        except OSError:
            rejected.append(str(current))
    return total, count, rejected


def _windows_processes(runner=subprocess.run) -> set[str]:
    if os.name != "nt":
        raise OSError("进程检查仅支持 Windows")
    cp = runner(
        ["tasklist.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=15, check=False, shell=False,
    )
    if cp.returncode != 0:
        raise RuntimeError("无法可靠读取 Windows 进程列表，拒绝清理缓存")
    found = set()
    for row in csv.reader(io.StringIO(cp.stdout or "")):
        if row:
            found.add(row[0].strip().casefold())
    return found


def preview_discovered_cache(profile: dict) -> dict:
    path = Path(str(profile.get("path", ""))).resolve(strict=True)
    app = str(profile.get("application", ""))
    category = str(profile.get("category", ""))
    if category not in {"browser_rebuildable_cache", "regenerable_media_cache"}:
        raise ValueError("当前版本只允许预览浏览器和 Adobe 媒体缓存")
    if path.name not in _ALLOWED_BASENAMES or _is_reparse(path) or not path.is_dir():
        raise ValueError("缓存路径不在允许名单内或不是普通目录")
    size, count, rejected = _walk_cache_bytes(path)
    return {
        "schema": "cdrivemaster.cache-clean-preview.v1",
        "application": app,
        "category": category,
        "path": str(path),
        "file_count": count,
        "logical_bytes": size,
        "rejected_count": len(rejected),
        "rejected_paths": rejected[:100],
        "execution_performed": False,
        "notice": "仅统计已识别的缓存目录；逻辑大小不是保证可释放空间，清理前必须关闭对应应用。",
    }


def clean_discovered_cache(
    profile: dict,
    confirmation: str = "",
    *,
    process_checker=None,
    free_space_reader=shutil.disk_usage,
) -> dict:
    """
    Delete contents only inside an exact, allow-listed browser/Adobe cache folder.
    The folder itself is preserved. Reparse points and unknown objects are blockers.
    """
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须明确确认短语 {CONFIRM_TOKEN}")
    preview = preview_discovered_cache(profile)
    path = Path(preview["path"])
    if preview["rejected_count"]:
        raise RuntimeError("缓存目录包含无法安全枚举的对象，拒绝清理")
    app = preview["application"]
    process_names = set()
    for key, names in _PROCESS_NAMES.items():
        if app == key or app.startswith(key + " "):
            process_names.update(names)
    if not process_names:
        raise ValueError("没有对应的应用进程保护规则，拒绝清理")
    checker = process_checker or _windows_processes
    running = {x.casefold() for x in checker()}
    active = sorted(process_names & running)
    if active:
        raise RuntimeError("对应应用仍在运行，拒绝清理：" + ", ".join(active))

    before_usage = free_space_reader(path)
    before = int(before_usage.free)
    removed_files = 0
    removed_bytes = 0
    failures = []
    # Re-enumerate immediately before mutation; only regular files/directories.
    try:
        entries = list(os.scandir(path))
    except OSError as exc:
        raise RuntimeError(f"无法读取缓存目录：{exc!r}") from exc

    for entry in entries:
        item = Path(entry.path)
        try:
            if entry.is_symlink() or _is_reparse(item):
                failures.append({"path": str(item), "error": "重解析点/符号链接，未触碰"})
                continue
            if entry.is_file(follow_symlinks=False):
                size = int(entry.stat(follow_symlinks=False).st_size)
                item.unlink()
                removed_files += 1
                removed_bytes += size
            elif entry.is_dir(follow_symlinks=False):
                # Refuse if any nested reparse point or inaccessible object exists.
                nested_size, nested_count, nested_rejected = _walk_cache_bytes(item)
                if nested_rejected:
                    failures.append({"path": str(item), "error": "子目录包含链接或无法枚举对象，未触碰"})
                    continue
                shutil.rmtree(item)
                removed_files += nested_count
                removed_bytes += nested_size
            else:
                failures.append({"path": str(item), "error": "未知文件类型，未触碰"})
        except OSError as exc:
            failures.append({"path": str(item), "error": repr(exc)})

    after_usage = free_space_reader(path)
    after = int(after_usage.free)
    space_measurement = compare_free_space(
        {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": getattr(before_usage, "total", None),
         "free_bytes": before, "captured_at": None},
        {"status": "SUCCEEDED", "path": str(path.resolve()), "total_bytes": getattr(after_usage, "total", None),
         "free_bytes": after, "captured_at": None},
    )
    return {
        "schema": "cdrivemaster.cache-clean-result.v1",
        "status": "SUCCEEDED" if not failures else "PARTIAL",
        "application": app,
        "path": str(path),
        "removed_file_count": removed_files,
        "removed_logical_bytes": removed_bytes,
        "free_before_bytes": before,
        "free_after_bytes": after,
        "actual_free_space_delta_bytes": after - before,
        "space_measurement": space_measurement,
        "failures": failures[:100],
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "cache_directory_preserved": path.exists(),
        "source_personal_data_touched": False,
        "notice": "仅清理明确识别的缓存目录内容；实际空闲空间变化受文件系统及同期活动影响，不保证等于逻辑文件大小。",
    }
