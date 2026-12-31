from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from .temp_quarantine import (
    MANIFEST_SCHEMA,
    _is_within,
    _reject_reparse_ancestors,
    _sha256_file,
)

EXPIRY_PLAN_SCHEMA = "cdrivemaster.quarantine-expiry-plan.v1"
DELETE_CONFIRM_PREFIX = "PERMANENTLY_DELETE_QUARANTINE_BATCH:"
DEFAULT_RETENTION_DAYS = 30


def build_quarantine_expiry_plan(
    manifest_path: str | Path,
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: float | None = None,
) -> dict:
    """Read-only eligibility plan; never deletes or modifies quarantined content."""
    if int(retention_days) < 30:
        raise ValueError("隔离保留期不得少于 30 天")
    raw_manifest = Path(manifest_path).absolute()
    if _reject_reparse_ancestors(raw_manifest):
        raise ValueError("隔离清单路径异常")
    manifest_file = raw_manifest.resolve(strict=True)
    if _reject_reparse_ancestors(manifest_file) or not manifest_file.is_file():
        raise ValueError("隔离清单路径无效")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("隔离清单版本无效")
    batch_root = manifest_file.parent.resolve(strict=True)
    quarantine_root = Path(manifest["quarantine_root"]).resolve(strict=True)
    if batch_root.parent != quarantine_root or not batch_root.is_relative_to(quarantine_root):
        raise ValueError("批次目录与隔离根目录不匹配")
    created = datetime.fromisoformat(manifest["created_at"].replace("Z", "+00:00"))
    if created.tzinfo is None:
        raise ValueError("隔离批次时间缺少时区信息")
    current = time.time() if now is None else float(now)
    age_seconds = max(0.0, current - created.timestamp())
    required_seconds = int(retention_days) * 86400
    eligible, blocked, eligible_bytes = [], [], 0
    for entry in manifest.get("moved_files", []):
        stored = Path(entry.get("quarantined_path", ""))
        reason = None
        try:
            if not _is_within(stored, batch_root) or stored == manifest_file:
                reason = "隔离文件路径越界"
            elif _reject_reparse_ancestors(stored):
                reason = "路径包含链接或重解析点，拒绝处理"
            elif not stored.exists() or not stored.is_file():
                reason = "隔离文件不存在或不是普通文件"
            elif stored.stat(follow_symlinks=False).st_nlink > 1:
                reason = "文件存在硬链接，拒绝永久删除"
            elif age_seconds < required_seconds:
                reason = "尚未达到隔离保留期"
            elif entry.get("sha256") and _sha256_file(stored).casefold() != str(entry["sha256"]).casefold():
                reason = "SHA-256 与隔离清单不一致"
            elif not entry.get("sha256"):
                reason = "旧版清单缺少 SHA-256，需人工单独复核"
            elif int(stored.stat(follow_symlinks=False).st_size) != int(entry.get("size_bytes", -1)):
                reason = "文件大小与隔离清单不一致"
        except OSError as exc:
            reason = f"文件检查失败：{exc!r}"
        row = {
            "path": str(stored),
            "size_bytes": int(entry.get("size_bytes") or 0),
            "sha256": entry.get("sha256"),
            "eligible": reason is None,
            "reason": "达到保留期且完整性校验通过" if reason is None else reason,
        }
        (eligible if reason is None else blocked).append(row)
        if reason is None:
            eligible_bytes += row["size_bytes"]

    return {
        "schema": EXPIRY_PLAN_SCHEMA,
        "batch_id": manifest.get("batch_id"),
        "manifest_path": str(manifest_file),
        "retention_days": int(retention_days),
        "batch_age_days": round(age_seconds / 86400, 2),
        "eligible_count": len(eligible),
        "eligible_bytes": eligible_bytes,
        "blocked_count": len(blocked),
        "eligible": eligible,
        "blocked": blocked,
        "read_only": True,
        "permanent_deletion_performed": False,
        "requires_confirmation": bool(eligible),
        "confirmation_phrase": f"{DELETE_CONFIRM_PREFIX}{manifest.get('batch_id')}",
        "notice": "本报告仅判断是否满足到期清理条件，不会删除文件。未达到保留期、哈希不匹配、旧版无哈希清单、链接/硬链接或路径异常均会阻止清理。",
    }


def permanently_delete_expired_quarantine(
    manifest_path: str | Path,
    confirmation: str = "",
    *,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: float | None = None,
) -> dict:
    """Delete only eligible, manifest-listed files after explicit batch-specific confirmation."""
    plan = build_quarantine_expiry_plan(
        manifest_path, retention_days=retention_days, now=now
    )
    expected = f"{DELETE_CONFIRM_PREFIX}{plan['batch_id']}"
    if confirmation != expected:
        raise PermissionError(f"必须逐字输入本批次确认短语：{expected}")
    if not plan["eligible"]:
        raise RuntimeError("本批次没有符合条件的文件，拒绝永久删除")

    manifest_file = Path(plan["manifest_path"])
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    eligible_by_path = {row["path"]: row for row in plan["eligible"]}
    deleted, failed, deleted_bytes = [], [], 0
    for entry in manifest.get("moved_files", []):
        raw_path = str(entry.get("quarantined_path", ""))
        if raw_path not in eligible_by_path:
            continue
        path = Path(raw_path)
        try:
            # Revalidate immediately before unlink to catch changes after preview.
            row = eligible_by_path[raw_path]
            if not _is_within(path, manifest_file.parent) or path == manifest_file:
                raise ValueError("路径越界")
            if _reject_reparse_ancestors(path) or not path.is_file():
                raise ValueError("文件路径异常")
            st = path.stat(follow_symlinks=False)
            if st.st_nlink > 1 or int(st.st_size) != row["size_bytes"]:
                raise ValueError("文件链接数或大小已变化")
            if _sha256_file(path).casefold() != str(row["sha256"]).casefold():
                raise ValueError("SHA-256 已变化")
            path.unlink()
            deleted.append({"path": raw_path, "size_bytes": row["size_bytes"]})
            deleted_bytes += row["size_bytes"]
            entry["permanently_deleted_at"] = datetime.now(timezone.utc).isoformat()
        except (OSError, ValueError) as exc:
            failed.append({"path": raw_path, "reason": repr(exc)})

    manifest["moved_files"] = [
        entry for entry in manifest.get("moved_files", [])
        if str(entry.get("quarantined_path", "")) not in {x["path"] for x in deleted}
    ]
    manifest.setdefault("deletion_history", []).append({
        "deleted_at": datetime.now(timezone.utc).isoformat(),
        "retention_days": int(retention_days),
        "deleted_count": len(deleted),
        "deleted_bytes": deleted_bytes,
        "failed_count": len(failed),
        "deleted": deleted,
        "failures": failed,
    })
    # Exclusive, unique scratch file: never overwrite a legacy quarantined payload.
    temp_manifest = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=manifest_file.parent,
                                         prefix=".manifest-", suffix=".tmp", delete=False) as stream:
            temp_manifest = Path(stream.name)
            json.dump(manifest, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_manifest, manifest_file)
    finally:
        if temp_manifest is not None:
            temp_manifest.unlink(missing_ok=True)
    return {
        "schema": "cdrivemaster.quarantine-expiry-delete-result.v1",
        "status": "SUCCEEDED" if not failed else "PARTIAL" if deleted else "FAILED",
        "deleted_file_count": len(deleted),
        "deleted_logical_bytes": deleted_bytes,
        "failed_count": len(failed),
        "failures": failed,
        "permanent_deletion_performed": bool(deleted),
        "manifest_path": str(manifest_file),
        "notice": "删除量是文件逻辑大小；磁盘实际可用空间变化必须另行复测确认。",
    }
