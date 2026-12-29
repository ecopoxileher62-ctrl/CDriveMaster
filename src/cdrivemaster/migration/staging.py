from __future__ import annotations

import os
import json
import stat
import shutil
import hashlib
import uuid
from pathlib import Path
from datetime import datetime, timezone

REPARSE = 0x0400
CHUNK = 1024 * 1024

def _is_reparse(path: Path, st: os.stat_result | None = None) -> bool:
    try:
        st = st or path.lstat()
        return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE)
    except OSError:
        return True

def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()

def _tree_manifest(root: Path, max_files: int = 200_000, max_total_bytes: int = 2 * 1024**4) -> tuple[list[dict], list[dict], int]:
    files: list[dict] = []
    rejected: list[dict] = []
    total = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                batch = list(entries)
        except OSError as exc:
            rejected.append({"path": str(current), "reason": repr(exc)})
            continue
        for entry in batch:
            path = Path(entry.path)
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                rejected.append({"path": str(path), "reason": repr(exc)})
                continue
            if _is_reparse(path, st):
                rejected.append({"path": str(path), "reason": "重解析点/符号链接不纳入自动迁移"})
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append(path)
            elif entry.is_file(follow_symlinks=False):
                rel = str(path.relative_to(root))
                row = {
                    "relative_path": rel,
                    "size_bytes": int(st.st_size),
                    "mtime_ns": int(st.st_mtime_ns),
                    "mode": stat.S_IMODE(st.st_mode),
                }
                if len(files) >= max_files:
                    rejected.append({"path": str(path), "reason": f"超过单次文件数量上限 {max_files}"})
                    continue
                if total + int(st.st_size) > max_total_bytes:
                    rejected.append({"path": str(path), "reason": f"超过单次数据量上限 {max_total_bytes} bytes"})
                    continue
                files.append(row)
                total += int(st.st_size)
            else:
                rejected.append({"path": str(path), "reason": "不支持的文件系统对象"})
    files.sort(key=lambda x: x["relative_path"].casefold())
    return files, rejected, total

def build_migration_plan(source: str, target_parent: str, min_free_margin_bytes: int = 512 * 1024 * 1024, require_different_volume: bool = False, max_files: int = 200_000, max_total_bytes: int = 2 * 1024**4) -> dict:
    """
    Read-only preflight. No copy, move, rename, junction or deletion.
    The destination is a new dedicated directory under target_parent.
    """
    src = Path(source).resolve(strict=True)
    dst_parent = Path(target_parent).resolve(strict=True)
    if not src.is_dir():
        raise ValueError("源路径必须是目录")
    if src == src.parent:
        raise ValueError("禁止迁移磁盘根目录")
    if _is_reparse(src):
        raise ValueError("源目录本身是重解析点")
    # Refuse obvious system/application roots; migration must target a specific
    # user-selected data/cache directory, never an entire Windows installation.
    forbidden_names = {
        "windows", "program files", "program files (x86)", "programdata",
        "system volume information", "$recycle.bin"
    }
    if src.name.casefold() in forbidden_names or src == Path(src.anchor):
        raise ValueError("禁止迁移系统根目录或系统/程序安装根目录")
    profile = Path.home().resolve()
    if src == profile:
        raise ValueError("禁止迁移整个用户配置根目录")
    if require_different_volume and src.drive.casefold() == dst_parent.drive.casefold():
        raise ValueError("目标必须位于不同磁盘卷，避免同卷搬迁无法释放 C 盘空间")
    try:
        dst_parent.relative_to(src)
        raise ValueError("目标目录不能位于源目录内部")
    except ValueError as exc:
        if str(exc) == "目标目录不能位于源目录内部":
            raise
    files, rejected, total = _tree_manifest(src, max_files=max_files, max_total_bytes=max_total_bytes)
    usage = shutil.disk_usage(dst_parent)
    required = total + int(min_free_margin_bytes)
    return {
        "schema": "cdrivemaster.migration-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(src),
        "target_parent": str(dst_parent),
        "target_name": f"{src.name}.CDM-Migrated-{uuid.uuid4().hex[:8]}",
        "file_count": len(files),
        "total_bytes": total,
        "target_free_bytes": usage.free,
        "required_free_bytes": required,
        "capacity_ok": usage.free >= required,
        "source_volume": src.drive,
        "target_volume": dst_parent.drive,
        "different_volume": src.drive.casefold() != dst_parent.drive.casefold(),
        "require_different_volume": require_different_volume,
        "max_files": max_files,
        "max_total_bytes": max_total_bytes,
        "manifest": files,
        "rejected": rejected,
        "copy_enabled": False,
        "link_enabled": False,
        "source_delete_enabled": False,
        "notice": "只读预检计划。不会复制、移动、改名、创建链接或删除源数据。",
    }

def execute_staging_copy(plan: dict, confirm: bool = False) -> dict:
    """
    Copy source tree to a new staging directory and verify SHA-256 for every file.
    The source remains untouched. This does NOT switch the application to the new
    location and does NOT create a junction/symlink.
    """
    if not confirm:
        raise PermissionError("必须明确确认后才允许复制到迁移暂存目录")
    if plan.get("schema") != "cdrivemaster.migration-plan.v1":
        raise ValueError("不支持的迁移计划")
    if not plan.get("capacity_ok"):
        raise OSError("目标磁盘可用空间不足，拒绝迁移")
    src = Path(plan["source"]).resolve(strict=True)
    target_parent = Path(plan["target_parent"]).resolve(strict=True)
    target_name = str(plan.get("target_name", ""))
    if not target_name or Path(target_name).name != target_name or target_name in {".", ".."}:
        raise ValueError("迁移目标名称无效，拒绝路径穿越")
    target = target_parent / target_name
    if _is_reparse(src) or _is_reparse(target_parent):
        raise ValueError("源目录或目标父目录已变为重解析点")
    if not src.is_dir() or not target_parent.is_dir():
        raise ValueError("源目录或目标父目录不可用")
    if plan.get("require_different_volume") and src.drive.casefold() == target_parent.drive.casefold():
        raise ValueError("迁移执行时复核失败：目标必须位于不同磁盘卷")
    if target.exists():
        raise FileExistsError(target)
    # Capacity may have changed since preflight; re-check immediately before copy.
    current_free = int(shutil.disk_usage(target_parent).free)
    required_free = int(plan.get("total_bytes", 0)) + 512 * 1024 * 1024
    if current_free < required_free:
        raise OSError("目标磁盘空间已不足（含安全余量），拒绝开始复制")
    if _is_reparse(src):
        raise ValueError("源目录类型已变化")
    # Rebuild manifest immediately before copying to detect plan drift.
    current, rejected, total = _tree_manifest(
        src, max_files=int(plan.get("max_files", 200_000)),
        max_total_bytes=int(plan.get("max_total_bytes", 2 * 1024**4))
    )
    if rejected or current != plan["manifest"] or total != plan["total_bytes"]:
        raise RuntimeError("源目录内容或元数据已变化，必须重新生成迁移计划")
    target.mkdir(parents=False, exist_ok=False)
    copied = []
    failures = []
    try:
        for item in plan["manifest"]:
            rel = Path(item["relative_path"])
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError(f"迁移清单包含越界相对路径：{item.get('relative_path')}")
            src_file = src / rel
            dst_file = target / rel
            try:
                st = src_file.lstat()
                if _is_reparse(src_file, st):
                    raise ValueError("复制前发现重解析点")
                if int(st.st_size) != item["size_bytes"] or int(st.st_mtime_ns) != item["mtime_ns"]:
                    raise RuntimeError("源文件在复制前发生变化")
                # Do not follow a destination directory that became a junction/reparse point.
                parent = dst_file.parent
                parent.mkdir(parents=True, exist_ok=True)
                cursor = parent
                while cursor != target and target in cursor.parents:
                    if _is_reparse(cursor):
                        raise ValueError(f"目标路径中出现重解析点：{cursor}")
                    cursor = cursor.parent
                shutil.copy2(src_file, dst_file, follow_symlinks=False)
                src_hash = _hash_file(src_file)
                dst_hash = _hash_file(dst_file)
                source_after = src_file.lstat()
                if (
                    int(source_after.st_size) != item["size_bytes"]
                    or int(source_after.st_mtime_ns) != item["mtime_ns"]
                    or _is_reparse(src_file, source_after)
                ):
                    raise RuntimeError("源文件在复制/哈希期间发生变化，拒绝标记为已验证")
                if src_hash != dst_hash:
                    raise IOError("SHA-256 校验失败")
                copied.append({
                    "relative_path": str(rel),
                    "size_bytes": int(st.st_size),
                    "sha256": src_hash,
                    "status": "VERIFIED",
                })
            except Exception as exc:
                failures.append({"relative_path": str(rel), "error": repr(exc)})
                raise
        return {
            "status": "STAGED_AND_VERIFIED",
            "source": str(src),
            "staging_directory": str(target),
            "target_free_before_copy_bytes": current_free,
            "verified_files": copied,
            "failed": failures,
            "source_modified": False,
            "junction_created": False,
            "source_deleted": False,
            "notice": "数据已复制并校验；原目录仍在原位。尚未切换路径，应用应继续使用原目录。",
        }
    except Exception:
        # Preserve partial staging for diagnosis/recovery; never touch source.
        return {
            "status": "COPY_FAILED_PARTIAL_STAGING_RETAINED",
            "source": str(src),
            "staging_directory": str(target),
            "verified_files": copied,
            "failed": failures,
            "source_modified": False,
            "junction_created": False,
            "source_deleted": False,
            "notice": "复制失败，源目录未修改；暂存副本保留供检查，不会自动删除。",
        }


def verify_staged_copy_for_release(staging_result: dict, process_checker=None, volume_checker=None) -> dict:
    """Read-only re-verification before a future source-release decision."""
    if staging_result.get("status") != "STAGED_AND_VERIFIED":
        raise ValueError("只有完整复制且首次校验通过的暂存结果才能复核")
    source = Path(staging_result["source"]).resolve(strict=True)
    target = Path(staging_result["staging_directory"]).resolve(strict=True)
    if not source.is_dir() or not target.is_dir():
        raise ValueError("源目录或暂存目录不存在")
    if _is_reparse(source) or _is_reparse(target):
        raise ValueError("源目录或暂存目录为重解析点，拒绝复核")
    if volume_checker is None:
        different_volume = bool(source.drive) and bool(target.drive) and (
            source.drive.casefold() != target.drive.casefold()
        )
    else:
        different_volume = bool(volume_checker(source, target))
    if not different_volume:
        raise ValueError("暂存副本与源目录不在不同磁盘卷，不能作为释放 C 盘空间的备份")

    expected = {}
    for row in staging_result.get("verified_files") or []:
        rel = Path(str(row.get("relative_path", "")))
        if not str(rel) or rel.is_absolute() or ".." in rel.parts:
            raise ValueError("已验证清单包含非法相对路径")
        key = str(rel).casefold()
        if key in expected:
            raise ValueError("已验证清单存在重复路径")
        expected[key] = row

    source_rows, source_rejected, source_total = _tree_manifest(source)
    target_rows, target_rejected, target_total = _tree_manifest(target)
    if source_rejected or target_rejected:
        return {
            "status": "BLOCKED_INCOMPLETE_TREE",
            "ready_for_manual_release_review": False,
            "source_rejected": source_rejected[:100],
            "target_rejected": target_rejected[:100],
            "source_deleted": False,
            "notice": "目录存在无法完整枚举的对象；不允许进入源数据释放审批。",
        }

    source_map = {x["relative_path"].casefold(): x for x in source_rows}
    target_map = {x["relative_path"].casefold(): x for x in target_rows}
    if set(source_map) != set(expected) or set(target_map) != set(expected):
        return {
            "status": "BLOCKED_FILE_SET_MISMATCH",
            "ready_for_manual_release_review": False,
            "source_file_count": len(source_map),
            "target_file_count": len(target_map),
            "expected_file_count": len(expected),
            "source_deleted": False,
            "notice": "源目录或暂存目录文件集合与首次已验证清单不一致。",
        }

    checked, mismatches = [], []
    for key, original in expected.items():
        rel = Path(original["relative_path"])
        source_file, target_file = source / rel, target / rel
        try:
            if _is_reparse(source_file) or _is_reparse(target_file):
                raise ValueError("文件变为重解析点")
            source_hash, target_hash = _hash_file(source_file), _hash_file(target_file)
            if source_hash != target_hash or source_hash != original.get("sha256"):
                raise ValueError("源/暂存 SHA-256 与首次校验记录不一致")
            if int(source_file.lstat().st_size) != int(original["size_bytes"]):
                raise ValueError("源文件大小与首次校验记录不一致")
            if int(target_file.lstat().st_size) != int(original["size_bytes"]):
                raise ValueError("暂存文件大小与首次校验记录不一致")
            checked.append({"relative_path": str(rel), "sha256": source_hash, "status": "REVERIFIED"})
        except Exception as exc:
            mismatches.append({"relative_path": str(rel), "reason": repr(exc)})

    if process_checker is None:
        from .restart_manager import check_directory_with_restart_manager
        process_checker = check_directory_with_restart_manager
    process_state = process_checker(str(source))
    process_safe = (
        process_state.get("status") == "NO_MATCHING_PROCESS"
        and process_state.get("safe_to_switch") is True
        and not process_state.get("errors")
        and not process_state.get("truncated", False)
    )
    ready = not mismatches and process_safe
    return {
        "status": "READY_FOR_MANUAL_RELEASE_REVIEW" if ready else "BLOCKED_REVERIFICATION",
        "ready_for_manual_release_review": ready,
        "source": str(source),
        "staging_directory": str(target),
        "source_volume": source.drive,
        "target_volume": target.drive,
        "different_volume": True,
        "source_file_count": len(source_rows),
        "target_file_count": len(target_rows),
        "verified_file_count": len(checked),
        "source_logical_bytes": source_total,
        "target_logical_bytes": target_total,
        "reverified": checked,
        "mismatches": mismatches,
        "process_check": process_state,
        "source_deleted": False,
        "deletion_authorized": False,
        "junction_created": False,
        "notice": (
            "复核只证明当前源目录与跨卷暂存副本一致，且 Restart Manager 未报告占用。"
            "这不是应用级健康验证，也不执行源文件删除；删除仍需单独审批和恢复方案。"
        ),
    }
