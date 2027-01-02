from __future__ import annotations

import os
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .cleanup_measurement import capture_free_space, compare_free_space
from ..windows_paths import is_reparse_point, scandir_entries, strip_extended

CONFIRM_TOKEN = "CLEAN-STALE-TEMP-FILES"
DEFAULT_MIN_AGE_DAYS = 7
MAX_SCAN_ENTRIES = 300_000


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        # Long paths fail for the plain lstat call; the extended form decides.
        return is_reparse_point(path)


def _has_reparse_ancestor(path: Path) -> bool:
    """Check the unresolved path, including every parent, before traversal."""
    return any(_is_reparse(part) for part in (*reversed(path.parents), path))


def _validated_temp_root(raw: Path) -> Path:
    if not raw.is_absolute() or ".." in raw.parts or _has_reparse_ancestor(raw):
        raise ValueError("临时目录路径异常或包含链接/重解析点")
    path = raw.resolve(strict=True)
    if path.name.casefold() != "temp" or not path.is_dir() or _has_reparse_ancestor(path):
        raise ValueError("临时目录无效或为重解析点")
    return path


def discover_temp_roots(env: dict | None = None, home: str | Path | None = None) -> list[dict]:
    """Return only standard per-user Temp and Windows Temp roots; never arbitrary paths."""
    env = dict(os.environ if env is None else env)
    home_input = Path(home or Path.home()).absolute()
    home_path = home_input.resolve()
    candidates: list[tuple[str, Path, str]] = []
    user_temp = home_input / "AppData" / "Local" / "Temp"
    candidates.append(("用户临时文件", user_temp, "USER_TEMP"))
    windir = env.get("WINDIR") or env.get("SystemRoot")
    if windir:
        candidates.append(("Windows 系统临时文件", Path(windir) / "Temp", "WINDOWS_TEMP"))
    found = []
    seen = set()
    for label, raw, kind in candidates:
        try:
            path = _validated_temp_root(raw)
            key = os.path.normcase(os.path.realpath(str(path)))
            if key in seen or not path.is_dir() or _is_reparse(path):
                continue
            if kind == "USER_TEMP":
                if not path.is_relative_to(home_path) or path.name.casefold() != "temp":
                    continue
            else:
                system_root = Path(windir).resolve(strict=True)
                if path != system_root / "Temp" or path.name.casefold() != "temp":
                    continue
            seen.add(key)
            # Preserve the caller-visible long path spelling; the preview/execute
            # stages independently resolve and validate the real filesystem path.
            found.append({"label": label, "kind": kind, "path": str(raw.absolute()),
                          "requires_administrator": kind == "WINDOWS_TEMP"})
        except (OSError, RuntimeError, ValueError):
            continue
    return found


def protected_design_file(path):
    return (path.suffix.casefold() in {".skp", ".skb", ".psd", ".psb", ".ai", ".indd", ".dwg", ".dwl", ".sv$"}
            or any(part.casefold().startswith(("photoshop temp", "sketchup", "autorecover", "autosave"))
                   for part in path.parts))


def _measure_old_files(root: Path, cutoff: float, max_entries: int = MAX_SCAN_ENTRIES) -> dict:
    files = directories = total = errors = skipped_recent = scanned = 0
    stack = [root]
    candidates = []
    while stack:
        current = stack.pop()
        try:
            if _has_reparse_ancestor(current):
                errors += 1
                continue
            entries = scandir_entries(current, scanner=os.scandir)
        except OSError:
            errors += 1
            continue
        for entry in entries:
            scanned += 1
            if scanned > max_entries:
                return {"file_count": files, "logical_bytes": total,
                        "directory_count": directories, "errors": errors + 1,
                        "skipped_recent": skipped_recent, "truncated": True,
                        "candidates": candidates}
            path = Path(strip_extended(entry.path))
            if protected_design_file(path.relative_to(root)):
                continue
            try:
                if entry.is_symlink() or _is_reparse(path):
                    errors += 1
                    continue
                if entry.is_dir(follow_symlinks=False):
                    directories += 1
                    stack.append(path)
                elif entry.is_file(follow_symlinks=False):
                    st = entry.stat(follow_symlinks=False)
                    if st.st_mtime <= cutoff:
                        files += 1
                        total += int(st.st_size)
                        candidates.append({"path": str(path), "size_bytes": int(st.st_size),
                                           "mtime": float(st.st_mtime)})
                    else:
                        skipped_recent += 1
                else:
                    errors += 1
            except OSError:
                errors += 1
    return {"file_count": files, "logical_bytes": total, "directory_count": directories,
            "errors": errors, "skipped_recent": skipped_recent, "truncated": False,
            "candidates": candidates}


def preview_stale_temp_files(root_info: dict, min_age_days: int = DEFAULT_MIN_AGE_DAYS,
                             *, now: float | None = None) -> dict:
    if min_age_days < 1 or min_age_days > 365:
        raise ValueError("临时文件最短保留天数必须在 1–365 天之间")
    path = _validated_temp_root(Path(str(root_info.get("path", ""))))
    kind = root_info.get("kind")
    if kind not in {"USER_TEMP", "WINDOWS_TEMP"} or path.name.casefold() != "temp":
        raise ValueError("目标不是允许的标准临时目录")
    if _is_reparse(path) or not path.is_dir():
        raise ValueError("临时目录无效或为重解析点")
    current = time.time() if now is None else now
    cutoff = current - min_age_days * 86400
    measured = _measure_old_files(path, cutoff)
    return {
        "schema": "cdrivemaster.stale-temp-preview.v1",
        "label": root_info.get("label", "临时文件"),
        "kind": kind,
        "path": str(path),
        "min_age_days": min_age_days,
        "cutoff_epoch": cutoff,
        **{k: v for k, v in measured.items() if k != "candidates"},
        "candidates": measured["candidates"],
        "requires_administrator": kind == "WINDOWS_TEMP",
        "execution_performed": False,
        "notice": "仅统计超过保留期限的普通文件；不删除近期文件、目录、链接或无法访问对象。逻辑大小不保证等于实际释放量。",
    }


def clean_stale_temp_files(preview: dict, confirmation: str = "", *,
                           admin_check=None, now: float | None = None,
                           progress_callback=None) -> dict:
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if preview.get("schema") != "cdrivemaster.stale-temp-preview.v1":
        raise ValueError("临时文件清理预览格式无效")
    if preview.get("truncated"):
        raise RuntimeError("扫描达到安全上限，拒绝执行；请缩小目录或另行分析")
    if preview.get("errors"):
        raise RuntimeError("预览发现链接或无法访问对象；为避免漏项，本次拒绝清理")
    path = _validated_temp_root(Path(preview["path"]))
    kind = preview.get("kind")
    if kind not in {"USER_TEMP", "WINDOWS_TEMP"} or path.name.casefold() != "temp" or _is_reparse(path):
        raise ValueError("临时目录在预览后发生变化，拒绝清理")
    if kind == "WINDOWS_TEMP":
        if os.name != "nt":
            raise OSError("Windows 系统临时目录清理仅支持 Windows")
        checker = admin_check
        if checker is None:
            import ctypes
            try:
                checker = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())
            except Exception:
                checker = lambda: False
        if not checker():
            raise PermissionError("清理 Windows 系统临时目录需要管理员权限；本工具不会自动提权")
    cutoff = float(preview["cutoff_epoch"])
    current = time.time() if now is None else now
    space_before = capture_free_space(path)
    removed_count = removed_bytes = failed_count = changed_count = 0
    failures = []
    # Revalidate every candidate immediately before unlinking. Never follow links.
    candidates = preview.get("candidates", [])
    total_candidates = len(candidates)
    for index, candidate in enumerate(candidates, start=1):
        item = Path(candidate["path"])
        try:
            if (not item.is_absolute() or ".." in item.parts
                    or not item.is_relative_to(path) or protected_design_file(item.relative_to(path)) or _has_reparse_ancestor(item)):
                failed_count += 1
                failures.append({"path": str(item), "reason": "路径越界或重解析点"})
                continue
            st = item.stat(follow_symlinks=False)
            if not item.is_file() or st.st_mtime > cutoff or st.st_mtime > current:
                changed_count += 1
                continue
            if int(st.st_size) != int(candidate["size_bytes"]) or float(st.st_mtime) != float(candidate["mtime"]):
                changed_count += 1
                continue
            if _has_reparse_ancestor(item):
                failed_count += 1
                failures.append({"path": str(item), "reason": "删除前路径发生变化或包含重解析点"})
                continue
            item.unlink()
            removed_count += 1
            removed_bytes += int(st.st_size)
        except FileNotFoundError:
            changed_count += 1
        except OSError as exc:
            failed_count += 1
            failures.append({"path": str(item), "reason": repr(exc)})
        finally:
            if progress_callback:
                try:
                    progress_callback({
                        "phase": "deleting",
                        "processed": index,
                        "total": total_candidates,
                        "removed": removed_count,
                        "failed": failed_count,
                        "changed": changed_count,
                        "current_path": str(item),
                    })
                except Exception:
                    # UI telemetry must never interrupt a filesystem safety operation.
                    pass
    space_after = capture_free_space(path)
    space_measurement = compare_free_space(space_before, space_after)
    return {
        "schema": "cdrivemaster.stale-temp-result.v1",
        "status": "SUCCEEDED" if failed_count == 0 and changed_count == 0 else
                  "PARTIAL" if removed_count else "NO_FILES_REMOVED",
        "path": str(path), "min_age_days": preview["min_age_days"],
        "removed_file_count": removed_count, "removed_logical_bytes": removed_bytes,
        "changed_or_missing_count": changed_count, "failed_count": failed_count,
        "failures": failures[:200],
        "space_measurement": space_measurement,
        "actual_free_space_delta_bytes": space_measurement.get("verified_free_space_delta_bytes"),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "directories_preserved": True, "reparse_points_followed": False,
        "notice": "只删除预览时已列出且执行前再次验证的过期普通文件；不删除目录或近期文件。实际空间净变化已测量，但包含同期系统活动影响。",
    }
