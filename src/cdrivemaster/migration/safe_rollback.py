from __future__ import annotations

import os
import json
import shutil
import hashlib
import uuid
from pathlib import Path
from datetime import datetime, timezone

from .staging import _is_reparse

CHUNK_SIZE = 1024 * 1024


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def _inventory(root: Path) -> tuple[list[dict], list[dict], int]:
    rows, rejected, total = [], [], 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                batch = list(entries)
        except OSError as exc:
            rejected.append({"path": str(current), "error": repr(exc)})
            continue
        for entry in batch:
            path = Path(entry.path)
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                rejected.append({"path": str(path), "error": repr(exc)})
                continue
            if _is_reparse(path, st):
                rejected.append({"path": str(path), "error": "reparse point not supported"})
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append(path)
            elif entry.is_file(follow_symlinks=False):
                rel = path.relative_to(root).as_posix()
                row = {
                    "relative_path": rel,
                    "size_bytes": int(st.st_size),
                    "mtime_ns": int(st.st_mtime_ns),
                    "sha256": _sha256(path),
                }
                rows.append(row)
                total += int(st.st_size)
            else:
                rejected.append({"path": str(path), "error": "unsupported filesystem object"})
    rows.sort(key=lambda x: x["relative_path"].casefold())
    return rows, rejected, total


def prepare_safe_rollback(activation_result: dict, process_check=None, confirm: bool = False) -> dict:
    """
    Copy the LIVE target back to a fresh directory beside the original source.
    This is the safe rollback preparation phase. It does not remove the junction,
    change the source path, or modify the original backup.
    """
    if not confirm:
        raise PermissionError("准备回滚副本需要明确确认")
    if process_check is None:
        raise RuntimeError("必须提供系统级进程/句柄检查；未完成检查时禁止生成回滚计划")
    process_state = process_check(activation_result.get("target"))
    if not isinstance(process_state, dict) or not process_state.get("safe_to_switch"):
        raise RuntimeError("目标目录仍被占用或占用状态未知，禁止回滚")
    if activation_result.get("status") != "ACTIVATED_BACKUP_RETAINED":
        raise ValueError("只接受已成功激活且保留原始备份的迁移记录")

    source = Path(activation_result["source_link"]).absolute()
    target = Path(activation_result["target"]).resolve(strict=True)
    original_backup = Path(activation_result["original_backup"]).absolute()

    if not target.is_dir() or not original_backup.is_dir():
        raise FileNotFoundError("当前目标目录或原始备份不存在")
    if source.exists() is False:
        raise FileNotFoundError("原路径联接不存在")
    if not (source.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(source))):
        raise RuntimeError("原路径不是可识别的符号链接/Junction，拒绝自动回滚")

    live_rows, live_rejected, live_bytes = _inventory(target)
    if live_rejected:
        raise RuntimeError(f"目标目录含不支持对象，拒绝自动回滚：{len(live_rejected)} 项")

    rollback_dir = source.with_name(f"{source.name}.CDM-Rollback-{uuid.uuid4().hex[:8]}")
    if rollback_dir.exists():
        raise FileExistsError(rollback_dir)

    return {
        "schema": "cdrivemaster.safe-rollback-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_link": str(source),
        "live_target": str(target),
        "original_backup": str(original_backup),
        "rollback_directory": str(rollback_dir),
        "file_count": len(live_rows),
        "total_bytes": live_bytes,
        "manifest": live_rows,
        "process_check": process_state,
        "copy_enabled": False,
        "commit_enabled": False,
        "notice": "仅生成回滚计划。正式准备副本和切换路径需分步明确确认。",
    }


def execute_rollback_copy(plan: dict, process_check=None, confirm: bool = False) -> dict:
    if not confirm:
        raise PermissionError("复制最新数据用于回滚需要明确确认")
    if process_check is None:
        raise RuntimeError("必须在复制前重新检查进程/句柄；未完成检查时禁止继续")
    process_state = process_check(plan.get("live_target"))
    if not isinstance(process_state, dict) or not process_state.get("safe_to_switch"):
        raise RuntimeError("目标目录仍被占用或占用状态未知，禁止回滚复制")
    if plan.get("schema") != "cdrivemaster.safe-rollback-plan.v1":
        raise ValueError("不支持的回滚计划格式")

    source_link = Path(plan["source_link"])
    live_target = Path(plan["live_target"]).resolve(strict=True)
    original_backup = Path(plan["original_backup"])
    rollback_dir = Path(plan["rollback_directory"])

    if not live_target.is_dir() or not original_backup.is_dir():
        raise FileNotFoundError("目标目录或原始备份不存在")
    if not (source_link.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(source_link))):
        raise RuntimeError("原路径联接状态已变化")
    if rollback_dir.exists():
        raise FileExistsError(rollback_dir)

    current, rejected, total = _inventory(live_target)
    if rejected or current != plan["manifest"] or total != plan["total_bytes"]:
        raise RuntimeError("迁移后的目标数据在计划生成后发生变化，请重新生成回滚计划")

    rollback_dir.mkdir(parents=False, exist_ok=False)
    copied = []
    try:
        for row in plan["manifest"]:
            rel = Path(row["relative_path"])
            src = live_target / rel
            dst = rollback_dir / rel
            st = src.lstat()
            if _is_reparse(src, st):
                raise RuntimeError(f"发现重解析点：{src}")
            if int(st.st_size) != row["size_bytes"] or int(st.st_mtime_ns) != row["mtime_ns"]:
                raise RuntimeError(f"文件发生变化：{src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst, follow_symlinks=False)
            if _sha256(dst) != row["sha256"]:
                raise IOError(f"SHA-256 校验失败：{dst}")
            copied.append(row["relative_path"])

        verify, verify_rejected, verify_bytes = _inventory(rollback_dir)
        if verify_rejected or verify != plan["manifest"] or verify_bytes != plan["total_bytes"]:
            raise RuntimeError("回滚副本最终复核失败")

        journal = {
            "schema": "cdrivemaster.rollback-journal.v1",
            "status": "ROLLBACK_COPY_VERIFIED_NOT_COMMITTED",
            "source_link": str(source_link),
            "live_target": str(live_target),
            "original_backup": str(original_backup),
            "rollback_directory": str(rollback_dir),
            "file_count": len(copied),
            "total_bytes": verify_bytes,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        journal_path = rollback_dir.with_suffix(".rollback-journal.json")
        journal_path.write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "status": "ROLLBACK_COPY_VERIFIED",
            "journal": str(journal_path),
            "rollback_directory": str(rollback_dir),
            "verified_files": len(copied),
            "source_link_untouched": True,
            "original_backup_untouched": True,
            "commit_enabled": False,
        }
    except Exception:
        # Keep partial rollback copy for diagnosis; do not remove anything automatically.
        return {
            "status": "ROLLBACK_COPY_FAILED_PARTIAL_RETAINED",
            "rollback_directory": str(rollback_dir),
            "verified_files": len(copied),
            "source_link_untouched": True,
            "original_backup_untouched": True,
        }


def commit_safe_rollback(copy_result: dict, confirm: bool = False) -> dict:
    """
    Windows-only commit. Requires verified rollback copy and a real Junction.
    The original backup is retained permanently by this operation.
    """
    if not confirm:
        raise PermissionError("最终回滚切换必须明确确认")
    if os.name != "nt":
        raise OSError("最终 Junction 回滚仅支持 Windows")
    if copy_result.get("status") != "ROLLBACK_COPY_VERIFIED":
        raise ValueError("回滚副本未通过完整验证")

    journal_path = Path(copy_result["journal"])
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    if journal.get("schema") != "cdrivemaster.rollback-journal.v1":
        raise ValueError("回滚日志格式不正确")

    source = Path(journal["source_link"])
    rollback_dir = Path(journal["rollback_directory"])
    original_backup = Path(journal["original_backup"])
    live_target = Path(journal["live_target"])

    if not source.exists() or not (hasattr(os.path, "isjunction") and os.path.isjunction(source)):
        raise RuntimeError("原路径不是 Windows Junction，拒绝切换")
    if not rollback_dir.is_dir() or not original_backup.is_dir() or not live_target.is_dir():
        raise FileNotFoundError("回滚副本、原始备份或当前目标缺失")

    # Re-hash the staged rollback copy before touching the active link.
    expected, rejected, _ = _inventory(live_target)
    actual, actual_rejected, _ = _inventory(rollback_dir)
    if rejected or actual_rejected or expected != actual:
        raise RuntimeError("当前目标与回滚副本不一致，拒绝切换")

    # Keep the live junction target intact. Remove only the junction entry, then
    # atomically rename the verified rollback directory into the original path.
    source.rmdir()
    try:
        os.replace(rollback_dir, source)
    except Exception as exc:
        return {
            "status": "COMMIT_FAILED_LINK_REMOVED",
            "error": repr(exc),
            "recovery_directory": str(rollback_dir),
            "original_backup": str(original_backup),
            "notice": "联接入口已移除但回滚目录仍保留；不要删除任何目录，按日志手动恢复。",
        }

    journal["status"] = "ROLLED_BACK_LATEST_DATA_RESTORED"
    journal["completed_at"] = datetime.now(timezone.utc).isoformat()
    journal_path.write_text(json.dumps(journal, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "status": "ROLLED_BACK_LATEST_DATA_RESTORED",
        "restored_source": str(source),
        "original_backup_retained": str(original_backup),
        "live_target_retained": str(live_target),
    }
