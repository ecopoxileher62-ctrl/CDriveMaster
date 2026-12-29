from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path


def _hash(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _manifest(root: Path, max_files: int, max_bytes: int) -> tuple[list[dict], list[dict], int]:
    rows, rejected, total = [], [], 0
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        attrs = int(getattr(st, "st_file_attributes", 0))
                        if entry.is_symlink() or (attrs & 0x400):
                            rejected.append({"path": entry.path, "reason": "reparse point/symlink"})
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            if len(rows) >= max_files or total + int(st.st_size) > max_bytes:
                                rejected.append({"path": entry.path, "reason": "inventory limit exceeded"})
                                continue
                            path = Path(entry.path)
                            rel = path.relative_to(root)
                            rows.append({
                                "relative_path": rel.as_posix(),
                                "size_bytes": int(st.st_size),
                                "mtime_ns": int(st.st_mtime_ns),
                            })
                            total += int(st.st_size)
                    except OSError as exc:
                        rejected.append({"path": entry.path, "reason": repr(exc)})
        except OSError as exc:
            rejected.append({"path": str(folder), "reason": repr(exc)})
    rows.sort(key=lambda x: x["relative_path"].casefold())
    return rows, rejected, total


def build_backup_transfer_plan(
    backup_directory: str,
    target_parent: str,
    min_free_margin_bytes: int = 512 * 1024 * 1024,
    max_files: int = 200_000,
    max_total_bytes: int = 2 * 1024**4,
    volume_id=None,
) -> dict:
    """
    Read-only preflight for copying a verified rollback backup to another volume.
    The original backup is never removed or modified by this module.
    """
    source = Path(backup_directory).resolve(strict=True)
    parent = Path(target_parent).resolve(strict=True)
    if not source.is_dir() or not parent.is_dir():
        raise ValueError("备份源和目标父目录都必须是已存在目录")
    if source == Path(source.anchor) or source.name.casefold() in {
        "windows", "program files", "program files (x86)", "programdata"
    }:
        raise ValueError("拒绝将系统目录作为备份源")
    get_volume = volume_id or (lambda path: path.drive.casefold())
    if get_volume(source) == get_volume(parent):
        raise ValueError("备份转存目标必须位于不同磁盘卷")
    try:
        parent.relative_to(source)
        raise ValueError("目标父目录不能位于备份源目录内部")
    except ValueError as exc:
        if str(exc) == "目标父目录不能位于备份源目录内部":
            raise
    rows, rejected, total = _manifest(source, max_files, max_total_bytes)
    usage = shutil.disk_usage(parent)
    required = total + max(0, int(min_free_margin_bytes))
    target_name = f"{source.name}.verified-backup"
    target = parent / target_name
    if target.exists():
        raise FileExistsError(f"目标备份目录已存在：{target}")
    return {
        "schema": "cdrivemaster.backup-transfer-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "target_parent": str(parent),
        "target": str(target),
        "source_volume": get_volume(source),
        "target_volume": get_volume(parent),
        "file_count": len(rows),
        "total_bytes": total,
        "target_free_bytes": int(usage.free),
        "required_free_bytes": required,
        "capacity_ok": usage.free >= required,
        "manifest": rows,
        "rejected": rejected,
        "max_files": max_files,
        "max_total_bytes": max_total_bytes,
        "read_only": True,
        "source_preserved": True,
        "source_deletion_authorized": False,
        "notice": "此计划只预检。转存后仍保留源备份；不会自动删除或清理任何目录。",
    }


def execute_backup_transfer(plan: dict, confirm: bool = False, volume_id=None) -> dict:
    """
    Copy a backup to another volume and verify every file. Never deletes source.
    Partial target is retained on failure for diagnosis; source remains untouched.
    """
    if not confirm:
        raise PermissionError("备份转存需要明确确认")
    if plan.get("schema") != "cdrivemaster.backup-transfer-plan.v1":
        raise ValueError("备份转存计划格式不正确")
    source = Path(plan["source"]).resolve(strict=True)
    parent = Path(plan["target_parent"]).resolve(strict=True)
    target = Path(plan["target"])
    get_volume = volume_id or (lambda path: path.drive.casefold())
    if get_volume(source) == get_volume(parent):
        raise RuntimeError("目标卷与源卷相同，拒绝转存")
    if target.exists():
        raise FileExistsError(target)
    if plan.get("rejected") or not plan.get("capacity_ok"):
        raise RuntimeError("预检存在拒绝项或目标空间不足，拒绝执行")

    current, rejected, total = _manifest(
        source, int(plan["max_files"]), int(plan["max_total_bytes"])
    )
    if rejected or current != plan["manifest"] or total != plan["total_bytes"]:
        raise RuntimeError("备份源在预检后发生变化，必须重新生成计划")

    shutil.disk_usage(parent)
    if shutil.disk_usage(parent).free < int(plan["required_free_bytes"]):
        raise RuntimeError("目标磁盘剩余空间已不足")
    target.mkdir(parents=False, exist_ok=False)
    copied = []
    try:
        for row in plan["manifest"]:
            src = source / row["relative_path"]
            dst = target / row["relative_path"]
            st = src.stat(follow_symlinks=False)
            if int(st.st_size) != row["size_bytes"] or int(st.st_mtime_ns) != row["mtime_ns"]:
                raise RuntimeError(f"备份源文件发生变化：{src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst, follow_symlinks=False)
            src_hash, dst_hash = _hash(src), _hash(dst)
            if src_hash != dst_hash:
                raise IOError(f"SHA-256 校验失败：{dst}")
            copied.append({
                "relative_path": row["relative_path"],
                "size_bytes": row["size_bytes"],
                "sha256": dst_hash,
            })

        # Re-inventory and hash destination to catch missing/extra/changed files.
        dest_rows, dest_rejected, dest_total = _manifest(
            target, int(plan["max_files"]), int(plan["max_total_bytes"])
        )
        if dest_rejected or dest_total != total or len(dest_rows) != len(plan["manifest"]):
            raise RuntimeError("目标备份最终清单校验失败")
        for row in dest_rows:
            dst = target / row["relative_path"]
            expected = next(x for x in copied if x["relative_path"] == row["relative_path"])
            if _hash(dst) != expected["sha256"]:
                raise RuntimeError(f"目标备份复核哈希失败：{dst}")

        receipt = {
            "schema": "cdrivemaster.backup-transfer-receipt.v1",
            "status": "BACKUP_COPIED_AND_VERIFIED_SOURCE_RETAINED",
            "source": str(source),
            "target": str(target),
            "file_count": len(copied),
            "total_bytes": total,
            "verified_files": copied,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_preserved": True,
            "source_deleted": False,
            "source_deletion_authorized": False,
            "notice": "跨卷备份副本已完成 SHA-256 校验；源备份仍保留。此收据不授权删除源备份。",
        }
        receipt_path = parent / f"{target.name}.transfer-receipt.json"
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        receipt["receipt_path"] = str(receipt_path)
        return receipt
    except Exception as exc:
        return {
            "schema": "cdrivemaster.backup-transfer-receipt.v1",
            "status": "TRANSFER_FAILED_PARTIAL_TARGET_RETAINED",
            "source": str(source),
            "target": str(target),
            "error": repr(exc),
            "source_preserved": True,
            "source_deleted": False,
            "notice": "转存失败；源备份未改动。部分目标副本保留供诊断，不自动清理。",
        }


def verify_backup_transfer_receipt(receipt_path: str) -> dict:
    """
    Independently re-verify a previously copied backup using its receipt.
    Read-only: neither source nor target is modified.
    """
    receipt_file = Path(receipt_path).resolve(strict=True)
    receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    if receipt.get("schema") != "cdrivemaster.backup-transfer-receipt.v1":
        raise ValueError("备份转存收据格式不正确")
    if receipt.get("status") != "BACKUP_COPIED_AND_VERIFIED_SOURCE_RETAINED":
        raise RuntimeError("收据未记录成功的完整转存")
    source = Path(receipt["source"]).resolve(strict=True)
    target = Path(receipt["target"]).resolve(strict=True)
    if not source.is_dir() or not target.is_dir():
        raise FileNotFoundError("源备份或转存副本不存在")

    expected = receipt.get("verified_files", [])
    if len(expected) != int(receipt.get("file_count", -1)):
        raise RuntimeError("收据文件数量字段不一致")
    checked = []
    for row in expected:
        rel = Path(row["relative_path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise RuntimeError("收据包含越界相对路径")
        src, dst = source / rel, target / rel
        if not src.is_file() or not dst.is_file():
            raise RuntimeError(f"源/目标文件缺失：{rel}")
        src_hash, dst_hash = _hash(src), _hash(dst)
        if src_hash != row["sha256"] or dst_hash != row["sha256"]:
            raise RuntimeError(f"SHA-256 不匹配：{rel}")
        if src.stat().st_size != row["size_bytes"] or dst.stat().st_size != row["size_bytes"]:
            raise RuntimeError(f"文件大小不匹配：{rel}")
        checked.append({"relative_path": str(rel), "sha256": dst_hash})
    if sum(int(x["size_bytes"]) for x in expected) != int(receipt["total_bytes"]):
        raise RuntimeError("收据总字节数不一致")
    return {
        "schema": "cdrivemaster.backup-verification.v1",
        "status": "BACKUP_RECEIPT_REVERIFIED",
        "receipt": str(receipt_file),
        "source": str(source),
        "target": str(target),
        "file_count": len(checked),
        "total_bytes": int(receipt["total_bytes"]),
        "source_preserved": True,
        "target_verified": True,
        "deletion_authorized": False,
        "notice": "转存收据已重新核验；此结果不授权删除源备份。",
    }


def execute_backup_restore_drill(
    receipt_path: str,
    restore_parent: str,
    confirm: bool = False,
    volume_id=None,
) -> dict:
    """
    Restore-drill copy to a NEW, empty, separate directory.
    Never writes into the live application path and never deletes source/backup.
    """
    if not confirm:
        raise PermissionError("备份恢复演练需要明确确认")
    verification = verify_backup_transfer_receipt(receipt_path)
    source = Path(verification["target"])
    parent = Path(restore_parent).resolve(strict=True)
    if not parent.is_dir():
        raise ValueError("恢复演练目标必须是已存在目录")
    get_volume = volume_id or (lambda path: path.drive.casefold())
    if get_volume(source) == get_volume(parent):
        raise ValueError("恢复演练应选择与备份副本不同的磁盘卷")
    restore_dir = parent / f"{source.name}.restore-drill"
    if restore_dir.exists():
        raise FileExistsError(restore_dir)

    required = int(verification["total_bytes"])
    if shutil.disk_usage(parent).free < required + 256 * 1024 * 1024:
        raise RuntimeError("恢复演练目标空间不足（需额外保留 256 MiB 余量）")

    receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    restore_dir.mkdir(parents=False, exist_ok=False)
    copied = []
    try:
        for row in receipt["verified_files"]:
            rel = Path(row["relative_path"])
            src, dst = source / rel, restore_dir / rel
            if rel.is_absolute() or ".." in rel.parts:
                raise RuntimeError("收据包含越界相对路径")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst, follow_symlinks=False)
            digest = _hash(dst)
            if digest != row["sha256"]:
                raise IOError(f"恢复演练哈希不匹配：{rel}")
            copied.append(str(rel))

        for row in receipt["verified_files"]:
            rel = Path(row["relative_path"])
            if _hash(restore_dir / rel) != row["sha256"]:
                raise IOError(f"恢复演练最终复核失败：{rel}")
        result = {
            "schema": "cdrivemaster.backup-restore-drill.v1",
            "status": "RESTORE_DRILL_VERIFIED",
            "receipt": str(Path(receipt_path).resolve()),
            "backup_source": str(source),
            "restore_directory": str(restore_dir),
            "file_count": len(copied),
            "total_bytes": required,
            "all_files_hash_verified": True,
            "live_application_path_modified": False,
            "source_backup_preserved": True,
            "backup_copy_preserved": True,
            "deletion_authorized": False,
            "notice": "恢复演练副本已校验；这不是应用启动验收，也不授权删除任何备份。",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        report = restore_dir.with_name(restore_dir.name + ".restore-drill.json")
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["report_path"] = str(report)
        return result
    except Exception as exc:
        return {
            "schema": "cdrivemaster.backup-restore-drill.v1",
            "status": "RESTORE_DRILL_FAILED_PARTIAL_RETAINED",
            "restore_directory": str(restore_dir),
            "error": repr(exc),
            "source_backup_preserved": True,
            "backup_copy_preserved": True,
            "deletion_authorized": False,
        }


def build_backup_cleanup_readiness(
    receipt_path: str,
    restore_drill_report: str | None = None,
) -> dict:
    """
    Conservative, non-destructive readiness report. It never deletes anything.
    Even a PASS only means prerequisites were evidenced; a separate future
    destructive transaction and a second explicit approval would still be needed.
    """
    verification = verify_backup_transfer_receipt(receipt_path)
    checks = {
        "transfer_receipt_reverified": verification["status"] == "BACKUP_RECEIPT_REVERIFIED",
        "restore_drill_verified": False,
        "restore_drill_report_valid": False,
    }
    drill = None
    if restore_drill_report:
        report_path = Path(restore_drill_report).resolve(strict=True)
        drill = json.loads(report_path.read_text(encoding="utf-8"))
        restore_path_ok = False
        restore_path_reason = "恢复演练目录无效或缺失"
        try:
            backup_copy = Path(verification["target"]).resolve(strict=True)
            restore_dir = Path(str(drill.get("restore_directory", ""))).resolve(strict=True)
            restore_path_ok = (
                restore_dir.is_dir()
                and restore_dir != backup_copy
                and backup_copy not in restore_dir.parents
            )
            restore_path_reason = "PASS" if restore_path_ok else "恢复演练目录不能位于备份副本内部"
        except (OSError, RuntimeError, ValueError):
            restore_path_ok = False

        # A restore report must refer to this exact transfer receipt and backup copy.
        receipt_match = str(drill.get("receipt", "")) == verification["receipt"]
        backup_match = str(drill.get("backup_source", "")) == verification["target"]
        count_match = int(drill.get("file_count", -1)) == int(verification["file_count"])
        bytes_match = int(drill.get("total_bytes", -1)) == int(verification["total_bytes"])
        valid = (
            drill.get("schema") == "cdrivemaster.backup-restore-drill.v1"
            and drill.get("status") == "RESTORE_DRILL_VERIFIED"
            and drill.get("all_files_hash_verified") is True
            and drill.get("live_application_path_modified") is False
            and drill.get("source_backup_preserved") is True
            and drill.get("backup_copy_preserved") is True
            and drill.get("deletion_authorized") is False
            and receipt_match
            and backup_match
            and count_match
            and bytes_match
            and restore_path_ok
        )
        checks["restore_drill_report_valid"] = valid
        checks["restore_drill_verified"] = valid
        checks["restore_receipt_matches"] = receipt_match
        checks["restore_backup_path_matches"] = backup_match
        checks["restore_file_count_matches"] = count_match
        checks["restore_total_bytes_matches"] = bytes_match
        checks["restore_directory_isolated"] = restore_path_ok

    ready = all(checks.values())
    return {
        "schema": "cdrivemaster.backup-cleanup-readiness.v1",
        "status": "PREREQUISITES_EVIDENCED_REQUIRES_SEPARATE_APPROVAL" if ready else "NOT_READY",
        "checks": checks,
        "source_backup": verification["source"],
        "verified_backup_copy": verification["target"],
        "cleanup_executed": False,
        "deletion_authorized": False,
        "notice": (
            "即使前置证据齐全，也不代表可以自动删除。仍需 Windows 真机应用重启/读写验证、"
            "回滚演练、ACL/ADS/硬链接/重解析点核查、保留期策略和独立二次审批。"
        ),
    }
