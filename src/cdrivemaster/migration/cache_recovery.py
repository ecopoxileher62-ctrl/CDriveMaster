from __future__ import annotations

import hashlib
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

PLAN_SCHEMA = "cdrivemaster.cache-interruption-recovery-plan.v1"
RESULT_SCHEMA = "cdrivemaster.cache-interruption-recovery-result.v1"
JOURNAL_SCHEMA = "cdrivemaster.cache-cleanup-journal.v1"
MAX_RECOVERY_FILES = 100_000
MAX_RECOVERY_BYTES = 512 * 1024**3


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative(raw: str) -> Path:
    posix = PurePosixPath(str(raw).replace("\\", "/"))
    if not raw or posix.is_absolute() or any(part in {"", ".", ".."} for part in posix.parts):
        raise ValueError(f"非法恢复相对路径：{raw!r}")
    if len(posix.parts) == 0:
        raise ValueError("恢复相对路径不能为空")
    return Path(*posix.parts)


def _safe_parent_chain(root: Path, target: Path) -> bool:
    try:
        relative = target.parent.relative_to(root)
    except ValueError:
        return False
    cursor = root
    if _is_reparse(cursor):
        return False
    for part in relative.parts:
        cursor = cursor / part
        if cursor.exists() and _is_reparse(cursor):
            return False
    return True


def build_cache_interruption_recovery_plan(journal_path: str | Path) -> dict:
    """Read-only inspection of a retained cache-cleanup journal and its backup."""
    journal_file = Path(journal_path).absolute()
    if _is_reparse(journal_file):
        raise ValueError("事务日志不存在或为重解析点")
    journal_file = journal_file.resolve(strict=True)
    if not journal_file.is_file() or journal_file.name != "cache-cleanup-journal.json":
        raise ValueError("请选择 cache-cleanup-journal.json 事务日志")
    import json
    data = json.loads(journal_file.read_text(encoding="utf-8"))
    if data.get("schema") != JOURNAL_SCHEMA:
        raise ValueError("不支持的缓存清理事务日志格式")

    source_raw = Path(str(data.get("source", ""))).absolute()
    backup_raw = Path(str(data.get("backup_directory", ""))).absolute()
    if _is_reparse(source_raw) or _is_reparse(backup_raw):
        raise ValueError("源目录或备份目录是重解析点")
    source = source_raw.resolve(strict=True)
    backup = backup_raw.resolve(strict=True)
    if not source.is_dir() or not backup.is_dir():
        raise ValueError("源目录或备份目录不存在")
    if source == backup or source in backup.parents or backup in source.parents:
        raise ValueError("源目录和备份目录存在包含关系，拒绝恢复")
    if journal_file.parent != backup:
        raise ValueError("事务日志不位于其声明的备份目录内")

    rows = data.get("files")
    if not isinstance(rows, list) or not rows or len(rows) > MAX_RECOVERY_FILES:
        raise ValueError("事务日志文件清单为空或超出安全上限")
    if sum(int(row.get("size_bytes", -1)) for row in rows) > MAX_RECOVERY_BYTES:
        raise ValueError("恢复数据量超过安全上限")

    seen = set()
    missing = []
    conflicts = []
    invalid = []
    verified_backup = []
    for row in rows:
        try:
            rel = _safe_relative(row.get("relative_path", ""))
            key = rel.as_posix().casefold()
            if key in seen:
                raise ValueError("清单存在重复路径")
            seen.add(key)
            expected_size = int(row.get("size_bytes", -1))
            expected_hash = str(row.get("sha256", "")).casefold()
            if expected_size < 0 or len(expected_hash) != 64 or any(c not in "0123456789abcdef" for c in expected_hash):
                raise ValueError("文件大小或 SHA-256 字段无效")
            saved = backup / rel
            if not _safe_parent_chain(backup, saved) or _is_reparse(saved) or not saved.is_file():
                raise ValueError("备份文件缺失或路径包含重解析点")
            saved_stat = saved.stat(follow_symlinks=False)
            if int(saved_stat.st_size) != expected_size or _sha256(saved) != expected_hash:
                raise ValueError("备份文件大小或 SHA-256 校验失败")
            verified_backup.append({"relative_path": rel.as_posix(), "size_bytes": expected_size,
                                    "sha256": expected_hash})
            original = source / rel
            if not _safe_parent_chain(source, original):
                raise ValueError("源目标父目录包含重解析点或路径越界")
            if original.exists():
                if _is_reparse(original) or not original.is_file():
                    conflicts.append({"relative_path": rel.as_posix(), "reason": "原位置存在非普通文件"})
                else:
                    current_stat = original.stat(follow_symlinks=False)
                    if int(current_stat.st_size) == expected_size and _sha256(original) == expected_hash:
                        continue
                    conflicts.append({"relative_path": rel.as_posix(), "reason": "原位置存在不同内容，拒绝覆盖"})
            else:
                missing.append({"relative_path": rel.as_posix(), "size_bytes": expected_size,
                                "sha256": expected_hash})
        except Exception as exc:
            invalid.append({"entry": str(row.get("relative_path", "")), "reason": repr(exc)})

    ready = not conflicts and not invalid and len(verified_backup) == len(rows)
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "journal": str(journal_file),
        "journal_status": str(data.get("status", "UNKNOWN")),
        "source": str(source),
        "backup_directory": str(backup),
        "manifest_count": len(rows),
        "verified_backup_count": len(verified_backup),
        "already_restored_count": len(rows) - len(missing) - len(conflicts) - len(invalid),
        "missing_files": missing,
        "conflicts": conflicts,
        "invalid_entries": invalid,
        "recovery_bytes": sum(x["size_bytes"] for x in missing),
        "ready_for_recovery": ready,
        "execution_enabled": False,
        "source_delete_enabled": False,
        "overwrite_enabled": False,
        "notice": "只读恢复预检。仅当备份完整且原位置缺失时才可恢复；任何现存不同内容均不覆盖。",
    }


def execute_cache_interruption_recovery(plan: dict, *, confirm: bool = False) -> dict:
    """Restore missing files from a verified retained backup; never overwrite."""
    if not confirm:
        raise PermissionError("恢复操作必须明确确认")
    if plan.get("schema") != PLAN_SCHEMA or plan.get("ready_for_recovery") is not True:
        raise RuntimeError("恢复预检未通过，拒绝执行")
    source = Path(plan["source"]).resolve(strict=True)
    backup = Path(plan["backup_directory"]).resolve(strict=True)
    # Rebuild the plan immediately before execution to detect drift.
    fresh = build_cache_interruption_recovery_plan(plan["journal"])
    if (
        fresh.get("ready_for_recovery") is not True
        or fresh.get("source") != str(source)
        or fresh.get("backup_directory") != str(backup)
        or fresh.get("missing_files") != plan.get("missing_files")
    ):
        raise RuntimeError("恢复预检后源目录或备份发生变化，请重新生成计划")
    restored = []
    failures = []
    for row in fresh["missing_files"]:
        rel = _safe_relative(row["relative_path"])
        saved = backup / rel
        target = source / rel
        try:
            if not _safe_parent_chain(source, target) or _is_reparse(saved) or _is_reparse(source):
                raise ValueError("恢复路径包含重解析点或越界")
            if target.exists():
                raise FileExistsError("原位置已出现文件，拒绝覆盖")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not _safe_parent_chain(source, target):
                raise ValueError("创建目录后发现重解析点")
            with saved.open("rb") as stream, target.open("xb") as output:
                shutil.copyfileobj(stream, output, length=1024 * 1024)
                output.flush()
                os.fsync(output.fileno())
            if target.stat(follow_symlinks=False).st_size != int(row["size_bytes"]) or _sha256(target) != row["sha256"]:
                raise IOError("恢复文件 SHA-256 校验失败")
            restored.append({"relative_path": rel.as_posix(), "size_bytes": int(row["size_bytes"]),
                             "sha256": row["sha256"], "status": "RESTORED_AND_VERIFIED"})
        except Exception as exc:
            failures.append({"relative_path": rel.as_posix(), "reason": repr(exc)})
            break
    return {
        "schema": RESULT_SCHEMA,
        "status": "RESTORED_AND_VERIFIED" if not failures else "PARTIAL_RECOVERY_REQUIRES_REVIEW",
        "journal": fresh["journal"],
        "source": str(source),
        "backup_directory": str(backup),
        "restored_files": restored,
        "restored_count": len(restored),
        "failed": failures,
        "backup_retained": True,
        "overwritten_files": 0,
        "source_delete_enabled": False,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "notice": "仅恢复预检时缺失的文件；不覆盖任何现存文件，备份保留。部分恢复失败时请保留备份并人工检查。",
    }
