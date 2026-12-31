from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .temp_quarantine import _is_within, _reject_reparse_ancestors

CONFIRM_TOKEN = "QUARANTINE_OLD_WER_REPORTS"
WER_RELATIVE_TARGETS = (
    ("ReportQueue", Path("System32/config/systemprofile/AppData/Local/Microsoft/Windows/WER/ReportQueue")),
    ("ReportArchive", Path("System32/config/systemprofile/AppData/Local/Microsoft/Windows/WER/ReportArchive")),
)


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return True
    attrs = int(getattr(st, "st_file_attributes", 0))
    return path.is_symlink() or bool(attrs & 0x400)


def _same_volume(a: Path, b: Path) -> bool:
    try:
        return os.path.splitdrive(str(a.resolve()))[0].casefold() == os.path.splitdrive(str(b.resolve()))[0].casefold()
    except OSError:
        return False


def preview_old_wer_reports(
    windows_root: str | Path,
    quarantine_root: str | Path,
    *,
    min_age_days: int = 90,
    now: float | None = None,
    max_entries: int = 100_000,
) -> dict:
    if not 30 <= min_age_days <= 3650:
        raise ValueError("WER 报告保留期限必须在 30–3650 天之间")
    root = Path(windows_root).resolve(strict=True)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("Windows 根目录无效")
    quarantine = Path(quarantine_root).expanduser().absolute()
    if quarantine.exists() and _is_reparse(quarantine):
        raise ValueError("隔离目录不能是链接或重解析点")
    if quarantine.exists() and not quarantine.is_dir():
        raise ValueError("隔离目标不是目录")
    if not _same_volume(root, quarantine.parent if quarantine.parent.exists() else root):
        raise ValueError("隔离目录必须位于同一卷，以确保移动可逆且不跨卷复制")
    current = time.time() if now is None else float(now)
    cutoff = current - min_age_days * 86400
    candidates, errors, visited, truncated = [], 0, 0, False
    target_reports = []
    for label, relative in WER_RELATIVE_TARGETS:
        target = root / relative
        if not target.exists():
            target_reports.append({"label": label, "path": str(target), "status": "NOT_FOUND"})
            continue
        if _is_reparse(target) or not target.is_dir():
            errors += 1
            target_reports.append({"label": label, "path": str(target), "status": "BLOCKED"})
            continue
        local_count = 0
        stack = [target]
        while stack:
            current_dir = stack.pop()
            try:
                with os.scandir(current_dir) as entries:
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
                                if st.st_mtime <= cutoff:
                                    rel = p.relative_to(root)
                                    candidates.append({
                                        "source": str(p),
                                        "relative_path": str(rel),
                                        "size_bytes": int(st.st_size),
                                        "mtime": float(st.st_mtime),
                                        "category": label,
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
        target_reports.append({"label": label, "path": str(target), "status": "SCANNED",
                               "old_file_count": local_count})
        if truncated:
            break
    return {
        "schema": "cdrivemaster.wer-quarantine-preview.v1",
        "windows_root": str(root),
        "quarantine_root": str(quarantine),
        "min_age_days": min_age_days,
        "cutoff_epoch": cutoff,
        "candidate_count": len(candidates),
        "candidate_logical_bytes": sum(x["size_bytes"] for x in candidates),
        "candidates": candidates,
        "targets": target_reports,
        "errors": errors,
        "visited_entries": visited,
        "truncated": truncated,
        "read_only": True,
        "execution_performed": False,
        "notice": "只预览超过保留期的 WER 队列/归档普通文件；不包含 MEMORY.DMP、Minidump 或 LiveKernelReports。候选大小不等于实际释放量。",
    }


def quarantine_old_wer_reports(preview: dict, confirmation: str = "", *,
                               now: float | None = None) -> dict:
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if preview.get("schema") != "cdrivemaster.wer-quarantine-preview.v1":
        raise ValueError("WER 隔离预览格式无效")
    if preview.get("errors") or preview.get("truncated"):
        raise RuntimeError("预览存在异常或不完整，拒绝执行")
    root = Path(preview["windows_root"]).resolve(strict=True)
    quarantine = Path(preview["quarantine_root"]).absolute()
    if not _same_volume(root, quarantine.parent if quarantine.parent.exists() else root):
        raise RuntimeError("隔离目录卷发生变化，拒绝执行")
    if (quarantine.exists() and _is_reparse(quarantine)) or (quarantine.exists() and not quarantine.is_dir()):
        raise RuntimeError("隔离目录无效")
    quarantine.mkdir(parents=True, exist_ok=True)
    if _is_reparse(quarantine):
        raise RuntimeError("隔离目录创建后检测为重解析点")
    current = time.time() if now is None else float(now)
    cutoff = float(preview["cutoff_epoch"])
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    batch_root = quarantine / batch_id
    batch_root.mkdir()
    moved, bytes_moved, failures, changed = [], 0, [], 0
    try:
        for row in preview["candidates"]:
            source = Path(row["source"])
            try:
                if not _is_within(source, root) or _reject_reparse_ancestors(source):
                    failures.append({"source": str(source), "reason": "路径越界或重解析点"})
                    continue
                st = source.stat(follow_symlinks=False)
                if not source.is_file() or st.st_mtime > cutoff or st.st_mtime > current:
                    changed += 1
                    continue
                if int(st.st_size) != int(row["size_bytes"]) or float(st.st_mtime) != float(row["mtime"]):
                    changed += 1
                    continue
                destination = batch_root / row["relative_path"]
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists() or (destination.exists() and _is_reparse(destination)):
                    failures.append({"source": str(source), "reason": "隔离目标已存在或异常"})
                    continue
                os.replace(source, destination)
                moved.append({
                    "original_path": str(source),
                    "quarantined_path": str(destination),
                    "relative_path": row["relative_path"],
                    "size_bytes": int(st.st_size),
                    "mtime": float(st.st_mtime),
                })
                bytes_moved += int(st.st_size)
            except OSError as exc:
                failures.append({"source": str(source), "reason": repr(exc)})
        manifest = {
            "schema": "cdrivemaster.wer-quarantine-manifest.v1",
            "batch_id": batch_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "windows_root": str(root),
            "quarantine_root": str(quarantine),
            "moved_files": moved,
        }
        manifest_path = batch_root / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        # Best-effort rollback for unexpected failures during manifest creation.
        for item in reversed(moved):
            try:
                original = Path(item["original_path"])
                quarantined = Path(item["quarantined_path"])
                if quarantined.exists() and not original.exists():
                    original.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(quarantined, original)
            except OSError:
                pass
        raise
    return {
        "schema": "cdrivemaster.wer-quarantine-result.v1",
        "status": "SUCCEEDED" if not failures and not changed else "PARTIAL" if moved else "NO_FILES_MOVED",
        "batch_id": batch_id,
        "manifest_path": str(manifest_path),
        "moved_file_count": len(moved),
        "moved_logical_bytes": bytes_moved,
        "changed_or_missing_count": changed,
        "failed_count": len(failures),
        "failures": failures[:200],
        "reversible": True,
        "note": "文件已移动到同卷隔离目录，未永久删除。Windows 释放空间需在后续快照中测量；隔离目录仍占用同一卷空间。",
    }


def restore_wer_quarantine(manifest_path: str | Path, confirmation: str = "") -> dict:
    if confirmation != "RESTORE_WER_REPORTS":
        raise PermissionError("必须输入确认短语 RESTORE_WER_REPORTS")
    manifest_file = Path(manifest_path).resolve(strict=True)
    if _is_reparse(manifest_file) or not manifest_file.is_file():
        raise ValueError("隔离清单无效")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("schema") != "cdrivemaster.wer-quarantine-manifest.v1":
        raise ValueError("隔离清单版本无效")
    restored, conflicts, failures = 0, [], []
    for item in reversed(manifest.get("moved_files", [])):
        source = Path(item["quarantined_path"])
        target = Path(item["original_path"])
        try:
            if not _is_within(source, manifest_file.parent) or _reject_reparse_ancestors(source) or not source.is_file():
                failures.append({"path": str(source), "reason": "隔离路径越界或异常"})
                continue
            if os.path.lexists(target):
                conflicts.append(str(target))
                continue
            if not _is_within(target, Path(manifest["windows_root"])) or _reject_reparse_ancestors(target.parent):
                failures.append({"path": str(target), "reason": "原始路径越界或包含重解析点"})
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
            restored += 1
        except OSError as exc:
            failures.append({"path": str(source), "reason": repr(exc)})
    return {
        "schema": "cdrivemaster.wer-quarantine-restore.v1",
        "status": "RESTORED" if not conflicts and not failures else "PARTIAL",
        "restored_file_count": restored,
        "conflicts": conflicts,
        "failures": failures,
        "note": "恢复操作不会覆盖后来新建的同名文件。",
    }
