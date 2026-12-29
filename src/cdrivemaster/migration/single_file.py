from __future__ import annotations

import hashlib
import os
import shutil
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

PLAN_SCHEMA = "cdrivemaster.single-file-migration-plan.v1"
RESULT_SCHEMA = "cdrivemaster.single-file-migration-result.v1"
CHUNK_SIZE = 1024 * 1024
DEFAULT_MARGIN_BYTES = 256 * 1024 * 1024


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_single_file_migration_plan(
    source_file: str | Path,
    target_directory: str | Path,
    *,
    margin_bytes: int = DEFAULT_MARGIN_BYTES,
    volume_checker=None,
) -> dict:
    """Read-only preflight for copying one user-selected file to another volume."""
    source_raw = Path(source_file).absolute()
    target_raw = Path(target_directory).absolute()
    if _is_reparse(source_raw):
        raise ValueError("源文件不存在、不可访问或为符号链接/重解析点")
    source = source_raw.resolve(strict=True)
    target = target_raw.resolve(strict=True)
    if not source.is_file() or not target.is_dir():
        raise ValueError("源必须是普通文件，目标必须是已存在的目录")
    if margin_bytes < 0:
        raise ValueError("安全余量不能为负数")
    source_stat = source.stat(follow_symlinks=False)
    target_stat = target.stat(follow_symlinks=False)
    if volume_checker is None:
        different_volume = int(source_stat.st_dev) != int(target_stat.st_dev)
    else:
        different_volume = bool(volume_checker(source, target))
    if not different_volume:
        raise ValueError("目标目录与源文件位于同一磁盘卷，复制不能释放 C 盘空间")
    size = int(source_stat.st_size)
    usage = shutil.disk_usage(target)
    required = size + int(margin_bytes)
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "target_directory": str(target),
        "target_name": source.name,
        "target": str(target / source.name),
        "size_bytes": size,
        "mtime_ns": int(source_stat.st_mtime_ns),
        "source_device": int(source_stat.st_dev),
        "target_device": int(target_stat.st_dev),
        "different_volume": True,
        "target_free_bytes": int(usage.free),
        "required_free_bytes": required,
        "capacity_ok": int(usage.free) >= required,
        "margin_bytes": int(margin_bytes),
        "copy_enabled": False,
        "source_delete_enabled": False,
        "notice": "只读预检；执行阶段只复制并校验，不删除源文件、不修改应用路径。",
    }


def execute_single_file_staging_copy(
    plan: dict,
    *,
    confirm: bool = False,
    volume_checker=None,
) -> dict:
    """Copy one file, verify SHA-256, and retain the original unchanged."""
    if not confirm:
        raise PermissionError("必须明确确认后才允许复制文件")
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("迁移计划格式无效")
    if not plan.get("capacity_ok"):
        raise OSError("目标磁盘空间不足")
    source = Path(plan["source"]).resolve(strict=True)
    target_dir = Path(plan["target_directory"]).resolve(strict=True)
    target = target_dir / str(plan["target_name"])
    if _is_reparse(source) or _is_reparse(target_dir):
        raise ValueError("源文件或目标目录已变为重解析点")
    if not source.is_file() or not target_dir.is_dir():
        raise ValueError("源文件或目标目录不可用")
    if target.exists():
        raise FileExistsError(f"目标文件已存在，不覆盖：{target}")
    source_stat = source.stat(follow_symlinks=False)
    target_stat = target_dir.stat(follow_symlinks=False)
    if volume_checker is None:
        different_volume = int(source_stat.st_dev) != int(target_stat.st_dev)
    else:
        different_volume = bool(volume_checker(source, target_dir))
    if not different_volume:
        raise ValueError("执行前复核发现目标与源位于同一磁盘卷")
    if (
        int(source_stat.st_size) != int(plan["size_bytes"])
        or int(source_stat.st_mtime_ns) != int(plan["mtime_ns"])
    ):
        raise RuntimeError("源文件在预检后发生变化，请重新生成计划")
    current_free = int(shutil.disk_usage(target_dir).free)
    required = int(plan["size_bytes"]) + int(plan["margin_bytes"])
    if current_free < required:
        raise OSError("目标磁盘可用空间已不足，拒绝复制")
    source_hash_before = _sha256(source)
    if _is_reparse(source):
        raise ValueError("源文件复制前变为重解析点")
    try:
        with source.open("rb") as src_stream, target.open("xb") as dst_stream:
            shutil.copyfileobj(src_stream, dst_stream, length=CHUNK_SIZE)
        shutil.copystat(source, target, follow_symlinks=False)
        source_stat_after = source.stat(follow_symlinks=False)
        target_stat_after = target.stat(follow_symlinks=False)
        source_hash_after = _sha256(source)
        target_hash = _sha256(target)
        if (
            int(source_stat_after.st_size) != int(plan["size_bytes"])
            or int(source_stat_after.st_mtime_ns) != int(plan["mtime_ns"])
            or _is_reparse(source)
        ):
            raise RuntimeError("源文件在复制期间发生变化")
        if (
            int(target_stat_after.st_size) != int(plan["size_bytes"])
            or source_hash_before != source_hash_after
            or source_hash_before != target_hash
        ):
            raise IOError("复制后大小或 SHA-256 校验失败")
        return {
            "schema": RESULT_SCHEMA,
            "status": "COPIED_AND_VERIFIED",
            "source": str(source),
            "target": str(target),
            "size_bytes": int(target_stat_after.st_size),
            "sha256": target_hash,
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "different_volume": True,
            "source_exists": source.exists(),
            "source_modified": False,
            "source_deleted": False,
            "rollback": "若确认目标副本无用，可单独删除目标副本；原文件仍保留。",
            "notice": "已完成跨卷复制和 SHA-256 校验；源文件仍保留，C 盘空间尚未释放。",
        }
    except Exception as exc:
        # A partial target may exist; preserve it for explicit inspection, never remove source.
        return {
            "schema": RESULT_SCHEMA,
            "status": "COPY_FAILED_TARGET_RETAINED",
            "source": str(source),
            "target": str(target),
            "error": repr(exc),
            "source_exists": source.exists(),
            "source_deleted": False,
            "notice": "复制或校验失败；源文件未修改。目标端可能存在不完整文件，请人工检查后处理。",
        }
