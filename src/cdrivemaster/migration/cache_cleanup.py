from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..platform_stat import entry_stat
from ..analysis.space_measurement import capture_volume_snapshot, compare_volume_snapshots

from . import su_temp

IS_WINDOWS = os.name == "nt"

ALLOWED_CATEGORIES = {
    su_temp.CATEGORY, su_temp.RECENT,
    "regenerable_media_cache",
    "browser_rebuildable_cache",
    "developer_package_cache",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _space_delta(before_free: int, after_free: int) -> dict:
    """Return signed volume free-space change; positive means more free space."""
    before = int(before_free)
    after = int(after_free)
    delta = after - before
    return {
        "free_before_bytes": before,
        "free_after_bytes": after,
        "net_free_delta_bytes": delta,
        "net_free_increase_bytes": max(0, delta),
        "net_free_decrease_bytes": max(0, -delta),
    }


def _inventory(root: Path, max_files: int, max_bytes: int, session=False, recent=False) -> tuple[list[dict], list[dict], int]:
    rows: list[dict] = []
    rejected: list[dict] = []
    total = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    if session and not su_temp.eligible(path, recent):
                        continue
                    from ..analysis.temp_cleaner import protected_design_file
                    if protected_design_file(path.relative_to(root)):
                        rejected.append({"path": str(path), "reason": "设计文件或恢复数据"})
                        continue
                    try:
                        st = entry_stat(entry, follow_symlinks=False)
                        attrs = int(getattr(st, "st_file_attributes", 0))
                        if entry.is_symlink() or (attrs & 0x400):
                            rejected.append({"path": str(path), "reason": "reparse point/symlink"})
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(path)
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            rejected.append({"path": str(path), "reason": "unsupported filesystem object"})
                            continue
                        # Cache cleanup must not unlink hard-linked data shared elsewhere.
                        if int(getattr(st, "st_nlink", 1)) != 1:
                            rejected.append({"path": str(path), "reason": "hard-linked file"})
                            continue
                        if len(rows) >= max_files or total + int(st.st_size) > max_bytes:
                            rejected.append({"path": str(path), "reason": "inventory limit exceeded"})
                            continue
                        rows.append({
                            "relative_path": path.relative_to(root).as_posix(),
                            "size_bytes": int(st.st_size),
                            "mtime_ns": int(st.st_mtime_ns),
                            "sha256": _sha256(path),
                        })
                        total += int(st.st_size)
                    except OSError as exc:
                        rejected.append({"path": str(path), "reason": repr(exc)})
        except OSError as exc:
            rejected.append({"path": str(folder), "reason": repr(exc)})
    rows.sort(key=lambda row: row["relative_path"].casefold())
    return rows, rejected, total



def _write_journal(backup: Path, payload: dict) -> Path:
    journal = backup / "cache-cleanup-journal.json"
    temporary = backup / "cache-cleanup-journal.json.tmp"
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, journal)
    return journal


def _safe_process_state(check, root: Path) -> dict:
    if check is None:
        raise RuntimeError("缺少 Windows Restart Manager 占用检查，拒绝清理")
    state = check(str(root))
    if not isinstance(state, dict) or not state.get("safe_to_switch"):
        raise RuntimeError(f"目录占用状态为占用或未知，拒绝清理：{state!r}")
    return state


def _volume_id(path: Path) -> int:
    device = int(path.stat().st_dev)
    if device <= 0:
        raise RuntimeError("无法确认磁盘卷身份，拒绝清理")
    return device


def build_cache_cleanup_plan(
    candidate: dict,
    backup_parent: str,
    process_check=None,
    volume_id=None,
    max_files: int = 100_000,
    max_total_bytes: int = 512 * 1024**3,
    min_free_margin_bytes: int = 256 * 1024**2,
) -> dict:
    """Read-only plan for evacuating only an explicitly discovered cache candidate."""
    if not isinstance(candidate, dict) or candidate.get("category") not in ALLOWED_CATEGORIES:
        raise ValueError("只允许已识别的可重建缓存候选，拒绝未知目录")
    session = candidate["category"] in (su_temp.CATEGORY, su_temp.RECENT)
    if session:
        su_temp.check_source(Path(candidate["path"]))
    elif candidate.get("migration_candidate") is not True:
        raise ValueError("候选未被识别为可迁移对象")
    root = Path(candidate["path"]).resolve(strict=True)
    parent = Path(backup_parent).resolve(strict=True)
    if not root.is_dir() or not parent.is_dir():
        raise ValueError("缓存目录和备份目标父目录必须存在")
    if root == Path(root.anchor) or root.parent == root:
        raise ValueError("拒绝对磁盘根目录执行缓存清理")
    if root == parent or root in parent.parents:
        raise ValueError("备份目标不能位于待清理缓存目录内部")
    get_volume = volume_id or _volume_id
    source_volume, backup_volume = get_volume(root), get_volume(parent)
    if source_volume == backup_volume:
        raise ValueError("备份必须位于另一块磁盘，不能用同卷移动冒充释放空间")

    process_state = _safe_process_state(process_check, root)
    rows, rejected, total = _inventory(root, max_files, max_total_bytes, session=session, recent=candidate["category"] == su_temp.RECENT)
    if rejected:
        raise RuntimeError(f"缓存目录存在重解析点、硬链接、权限异常或超限项目，拒绝整批执行：{len(rejected)} 项")
    usage = shutil.disk_usage(parent)
    required = total + max(0, int(min_free_margin_bytes))
    backup = parent / f"CDM-Cache-Backup-{uuid.uuid4().hex}"
    return {
        "schema": "cdrivemaster.cache-cleanup-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "application": str(candidate.get("application", "Unknown cache")),
        "category": candidate["category"],
        "source": str(root),
        "source_volume": source_volume,
        "backup_parent": str(parent),
        "backup_volume": backup_volume,
        "backup_directory": str(backup),
        "file_count": len(rows),
        "total_bytes": total,
        "source_free_before": int(shutil.disk_usage(root).free),
        "backup_free_bytes": int(usage.free),
        "required_backup_free_bytes": required,
        "capacity_ok": usage.free >= required,
        "manifest": rows,
        "rejected": rejected,
        "process_check": process_state,
        "read_only": True,
        "source_deletion_authorized": False,
        "notice": "仅生成计划。执行时先跨卷备份并逐文件校验，再清理源缓存；备份保留在目标卷。",
    }


def execute_cache_cleanup(plan: dict, process_check=None, confirm: bool = False, volume_id=None) -> dict:
    """Back up an approved cache to another volume, then delete only verified source files."""
    if not confirm:
        raise PermissionError("缓存清理需要用户明确确认")
    if not IS_WINDOWS:
        raise OSError("缓存实际清理仅允许在 Windows 10/11 上执行")
    if plan.get("schema") != "cdrivemaster.cache-cleanup-plan.v1":
        raise ValueError("缓存清理计划格式不正确")
    if plan.get("category") not in ALLOWED_CATEGORIES:
        raise ValueError("计划类别不在缓存白名单中")
    if plan.get("rejected"):
        raise RuntimeError("扫描存在拒绝项/异常/超限，不能执行部分清理")
    if not plan.get("capacity_ok"):
        raise RuntimeError("目标磁盘空间不足")

    session = plan["category"] in (su_temp.CATEGORY, su_temp.RECENT)
    if session:
        su_temp.check_source(Path(plan["source"]))
    root = Path(plan["source"]).resolve(strict=True)
    parent = Path(plan["backup_parent"]).resolve(strict=True)
    backup = Path(plan["backup_directory"])
    get_volume = volume_id or _volume_id
    if get_volume(root) != plan.get("source_volume") or get_volume(parent) != plan.get("backup_volume"):
        raise RuntimeError("磁盘卷身份已变化，拒绝执行")
    if get_volume(root) == get_volume(parent):
        raise RuntimeError("备份目标与源缓存位于同一卷，拒绝执行")
    if backup.exists():
        raise FileExistsError(backup)

    process_state = _safe_process_state(process_check, root)
    current, rejected, total = _inventory(root, max(len(plan["manifest"]) + 1, 1), max(int(plan["total_bytes"]) + 1, 1), session=session, recent=plan["category"] == su_temp.RECENT)
    if rejected or current != plan["manifest"] or total != plan["total_bytes"]:
        raise RuntimeError("缓存目录在计划后发生变化；请重新扫描并生成计划")
    if shutil.disk_usage(parent).free < int(plan["required_backup_free_bytes"]):
        raise RuntimeError("目标磁盘空间已不足")

    backup_before = capture_volume_snapshot(parent)
    backup.mkdir(parents=False, exist_ok=False)
    copied: list[dict] = []
    try:
        # Phase 1: create a verified cross-volume recovery copy.
        for row in plan["manifest"]:
            rel = Path(row["relative_path"])
            if rel.is_absolute() or ".." in rel.parts:
                raise RuntimeError("计划包含越界相对路径")
            src, dst = root / rel, backup / rel
            st = src.stat(follow_symlinks=False)
            if int(st.st_size) != row["size_bytes"] or int(st.st_mtime_ns) != row["mtime_ns"]:
                raise RuntimeError(f"缓存文件在复制前发生变化：{src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst, follow_symlinks=False)
            if _sha256(src) != row["sha256"] or _sha256(dst) != row["sha256"]:
                raise IOError(f"备份 SHA-256 校验失败：{rel}")
            copied.append({**row})

        backup_rows, backup_rejected, backup_total = _inventory(
            backup, max(len(plan["manifest"]) + 1, 1), max(int(plan["total_bytes"]) + 1, 1)
        )
        if backup_rejected or backup_total != total or len(backup_rows) != len(plan["manifest"]):
            raise RuntimeError("跨卷备份最终清单校验失败")
        for row in backup_rows:
            if _sha256(backup / row["relative_path"]) != row["sha256"]:
                raise RuntimeError("跨卷备份最终哈希复核失败")

        journal_data = {
            "schema": "cdrivemaster.cache-cleanup-journal.v1",
            "status": "BACKUP_VERIFIED_SOURCE_NOT_YET_CLEANED",
            "application": plan["application"],
            "source": str(root),
            "backup_directory": str(backup),
            "file_count": len(plan["manifest"]),
            "total_bytes": total,
            "files": plan["manifest"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_deletion_authorized_by_user": True,
        }
        journal_path = _write_journal(backup, journal_data)

        # Phase 2: recheck process handles and exact source snapshot immediately before deletion.
        process_state = _safe_process_state(process_check, root)
        current, rejected, current_total = _inventory(
            root, max(len(plan["manifest"]) + 1, 1), max(int(plan["total_bytes"]) + 1, 1), session=session, recent=plan["category"] == su_temp.RECENT
        )
        if rejected or current != plan["manifest"] or current_total != total:
            raise RuntimeError("备份完成后源缓存发生变化，拒绝删除源文件")

        # Measure immediately before deletion, not when the plan was created.
        # This excludes time spent reviewing the plan and copying the backup.
        if session:
            su_temp.check_source(root)
        source_before = capture_volume_snapshot(root)
        if source_before.get("status") != "SUCCEEDED":
            raise RuntimeError("删除前无法测量源卷，拒绝清理")
        source_free_before_delete = source_before.get("free_bytes")
        deleted: list[dict] = []
        try:
            for row in plan["manifest"]:
                src = root / row["relative_path"]
                st = src.stat(follow_symlinks=False)
                if int(st.st_size) != row["size_bytes"] or int(st.st_mtime_ns) != row["mtime_ns"]:
                    raise RuntimeError(f"删除前文件状态变化：{src}")
                if _sha256(src) != row["sha256"]:
                    raise RuntimeError(f"删除前哈希变化：{src}")
                if session and (src.parent != root or not su_temp.eligible(src, plan["category"] == su_temp.RECENT) or su_temp._has_reparse_ancestor(src)):
                    raise RuntimeError("临时文件已改变，停止清理")
                src.unlink()
                deleted.append(row)
        except Exception:
            # Restore every already-deleted file from the verified backup.
            restore_errors = []
            for row in deleted:
                src, saved = root / row["relative_path"], backup / row["relative_path"]
                try:
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(saved, src, follow_symlinks=False)
                    if _sha256(src) != row["sha256"]:
                        raise IOError("恢复哈希不匹配")
                except Exception as restore_exc:
                    restore_errors.append({"path": str(src), "error": repr(restore_exc)})
            if restore_errors:
                journal_data["status"] = "ROLLBACK_INCOMPLETE_REQUIRES_MANUAL_RESTORE"
                journal_data["restore_errors"] = restore_errors
                _write_journal(backup, journal_data)
                return {
                    "status": "CLEANUP_FAILED_ROLLBACK_INCOMPLETE",
                    "backup_directory": str(backup),
                    "deleted_count_before_failure": len(deleted),
                    "restore_errors": restore_errors,
                    "source_backup_retained": True,
                    "notice": "发生异常且自动恢复不完整；不要删除备份目录，请立即从备份恢复。",
                }
            journal_data["status"] = "DELETE_FAILED_SOURCE_RESTORED_FROM_BACKUP"
            _write_journal(backup, journal_data)
            raise

        source_after = capture_volume_snapshot(root)
        source_measurement = compare_volume_snapshots(source_before, source_after)
        backup_measurement = compare_volume_snapshots(backup_before, capture_volume_snapshot(parent))
        free_after = source_after.get("free_bytes")
        delta = source_measurement["verified_free_space_delta_bytes"]
        space_delta = _space_delta(source_free_before_delete, free_after) if delta is not None else None
        journal_data["status"] = "SOURCE_CACHE_FILES_REMOVED_BACKUP_RETAINED"
        journal_data["completed_at"] = datetime.now(timezone.utc).isoformat()
        journal_data["source_free_before_plan"] = int(plan["source_free_before"])
        journal_data["source_free_before_delete"] = source_free_before_delete
        journal_data["source_free_after"] = free_after
        journal_data["measured_volume_free_delta"] = delta
        journal_data["space_measurement"] = source_measurement
        journal_data["backup_space_measurement"] = backup_measurement
        journal_data["measured_space_delta"] = space_delta
        journal_data["logical_bytes_evacuated"] = total
        _write_journal(backup, journal_data)
        return {
            "schema": "cdrivemaster.cache-cleanup-result.v1",
            "status": "CACHE_EVACUATED_BACKUP_RETAINED",
            "application": plan["application"],
            "source": str(root),
            "backup_directory": str(backup),
            "journal": str(journal_path),
            "files_backed_up_and_deleted": len(deleted),
            "logical_bytes_evacuated": total,
            "source_free_before_plan": int(plan["source_free_before"]),
            "source_free_before_delete": source_free_before_delete,
            "source_free_after": free_after,
            "measured_volume_free_delta": delta,
            "space_measurement": source_measurement,
            "backup_space_measurement": backup_measurement,
            "measured_space_delta": space_delta,
            "backup_verified": True,
            "source_files_deleted": True,
            "backup_retained": True,
            "permanent_backup_deletion": False,
            "process_check": process_state,
            "notice": "源缓存文件已清理，跨卷恢复副本保留。源卷与备份卷分别测量（备份卷读数截至最终日志写入前）；同期系统活动可能影响结果。",
        }
    except Exception as exc:
        return {
            "schema": "cdrivemaster.cache-cleanup-result.v1",
            "status": "CACHE_CLEANUP_ABORTED_BACKUP_RETAINED",
            "error": repr(exc),
            "source": str(root),
            "backup_directory": str(backup),
            "source_preserved_or_restored": True,
            "backup_retained": True,
            "notice": "清理未完成；源文件保持原样或已从备份恢复，备份目录保留供诊断。",
        }


def restore_cache_cleanup_backup(journal_path: str, confirm: bool = False) -> dict:
    """
    Restore absent cache files from a verified cleanup backup.
    Existing destination files are never overwritten; the backup is never removed.
    """
    if not confirm:
        raise PermissionError("恢复缓存备份需要用户明确确认")
    journal_file = Path(journal_path).resolve(strict=True)
    if journal_file.name != "cache-cleanup-journal.json" or journal_file.is_symlink():
        raise ValueError("恢复日志路径无效")
    journal = json.loads(journal_file.read_text(encoding="utf-8"))
    if journal.get("schema") != "cdrivemaster.cache-cleanup-journal.v1":
        raise ValueError("恢复日志格式不受支持")
    if journal.get("status") != "SOURCE_CACHE_FILES_REMOVED_BACKUP_RETAINED":
        raise RuntimeError("该事务不是已完成且备份保留的缓存清理事务")
    backup_root = journal_file.parent.resolve(strict=True)
    if Path(journal.get("backup_directory", "")).resolve(strict=True) != backup_root:
        raise RuntimeError("备份目录与日志记录不一致")
    source_root = Path(journal["source"]).resolve(strict=True)
    if not source_root.is_dir() or source_root == Path(source_root.anchor):
        raise RuntimeError("原始缓存目录不存在或范围异常")

    restored, conflicts, failures, restored_bytes = 0, [], [], 0
    for row in journal.get("files", []):
        rel = Path(str(row.get("relative_path", "")))
        if rel.is_absolute() or not rel.parts or ".." in rel.parts:
            failures.append({"path": str(rel), "reason": "清单相对路径越界"})
            continue
        saved = (backup_root / rel)
        destination = source_root / rel
        try:
            if not saved.is_relative_to(backup_root) or not saved.is_file() or saved.is_symlink():
                raise RuntimeError("备份文件缺失或路径异常")
            if destination.exists():
                conflicts.append(str(destination))
                continue
            # Refuse any reparse point in the destination ancestry.
            parent = destination.parent
            chain = []
            while parent != source_root and parent != parent.parent:
                chain.append(parent)
                parent = parent.parent
            if parent != source_root:
                raise RuntimeError("恢复目标父目录越出原缓存目录")
            for folder in reversed(chain):
                if folder.exists() and (folder.is_symlink() or
                    bool(int(getattr(folder.lstat(), "st_file_attributes", 0)) & 0x400)):
                    raise RuntimeError("恢复目标路径包含链接/重解析点")
            if _sha256(saved) != row["sha256"] or saved.stat().st_size != int(row["size_bytes"]):
                raise RuntimeError("备份文件哈希或大小校验失败")
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_name(destination.name + ".cdrivemaster-restore-" + uuid.uuid4().hex)
            try:
                shutil.copy2(saved, temporary, follow_symlinks=False)
                if _sha256(temporary) != row["sha256"]:
                    raise IOError("恢复临时副本哈希校验失败")
                os.replace(temporary, destination)
            finally:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            restored += 1
            restored_bytes += int(row["size_bytes"])
        except Exception as exc:
            failures.append({"path": str(destination), "reason": repr(exc)})

    return {
        "schema": "cdrivemaster.cache-cleanup-restore-result.v1",
        "status": "RESTORED" if not conflicts and not failures else "PARTIAL",
        "restored_file_count": restored,
        "restored_logical_bytes": restored_bytes,
        "conflict_count": len(conflicts),
        "conflicts": conflicts[:200],
        "failure_count": len(failures),
        "failures": failures[:200],
        "backup_retained": backup_root.exists(),
        "backup_modified": False,
        "notice": "只恢复原位置不存在且哈希通过的文件；不会覆盖现有文件，也不会删除备份副本。",
    }
