from __future__ import annotations

import os
import json
import uuid
import shutil
import hashlib
from pathlib import Path
from datetime import datetime, timezone
from typing import Iterable

from .policy import classify_candidate

ALLOWED_RULE_IDS = {
    "TEMP-USER-001", "TEMP-WINDOWS-001", "BROWSER-CACHE-002",
    "FIREFOX-CACHE-001", "ADOBE-MEDIA-CACHE-001",
}
CONFIRM_TOKEN = "QUARANTINE-APPROVED-FILES"
SCHEMA = "cdrivemaster.quarantine-plan.v2"
RESULT_SCHEMA = "cdrivemaster.quarantine-result.v2"


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
        return True
    except (OSError, ValueError):
        return False


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x0400)
    except OSError:
        return True


def _identity(path: Path) -> dict:
    st = path.stat(follow_symlinks=False)
    return {
        "size_bytes": int(st.st_size),
        "mtime_ns": int(st.st_mtime_ns),
        "device": int(getattr(st, "st_dev", 0)),
        "inode": int(getattr(st, "st_ino", 0)),
        "nlink": int(getattr(st, "st_nlink", 1)),
    }


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def build_quarantine_plan(
    candidates: list[dict],
    approved_roots: Iterable[str],
    quarantine_dir: str,
) -> dict:
    """Create a read-only, narrow, same-volume reversible quarantine plan."""
    roots = [Path(x).resolve(strict=True) for x in approved_roots]
    if not roots:
        raise ValueError("必须明确批准至少一个源目录")
    qdir = Path(quarantine_dir).resolve(strict=False)
    items, rejected = [], []
    for item in candidates:
        raw = str(item.get("path", ""))
        path = Path(raw)
        rule_id = item.get("rule_id", "")
        try:
            st = path.lstat()
            if not path.is_file() or _is_reparse(path):
                raise ValueError("不是普通文件或属于重解析点")
            if int(getattr(st, "st_nlink", 1)) > 1:
                raise ValueError("硬链接文件不允许进入隔离区")
            if rule_id not in ALLOWED_RULE_IDS:
                raise ValueError("规则不在允许列表")
            matched_root = next((r for r in roots if _is_within(path, r)), None)
            if matched_root is None:
                raise ValueError("文件不在用户明确批准的目录内")
            policy = classify_candidate(str(path), int(st.st_size), rule_id)
            if policy.decision not in {"REVIEW_CACHE", "REVIEW_TEMP"}:
                raise ValueError(f"策略分类不允许暂存：{policy.decision}")
            resolved = path.resolve(strict=True)
            if qdir.drive.casefold() != resolved.drive.casefold():
                raise ValueError("暂存目录必须与源文件位于同一卷")
            if qdir == matched_root or _is_within(qdir, matched_root):
                raise ValueError("暂存目录不能位于批准源目录内部")
            if _is_within(matched_root, qdir):
                raise ValueError("暂存目录不能是源目录的父目录")
            identity = _identity(path)
            items.append({
                "source": str(resolved),
                "approved_root": str(matched_root),
                **identity,
                "rule_id": rule_id,
                "category": item.get("category", ""),
                "risk": item.get("risk", ""),
                "status": "PLANNED",
            })
        except Exception as exc:
            rejected.append({"path": raw, "reason": str(exc)})

    return {
        "schema": SCHEMA,
        "plan_id": uuid.uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "approved_roots": [str(x) for x in roots],
        "quarantine_dir": str(qdir),
        "items": items,
        "rejected": rejected,
        "execution_enabled": True,
        "permanent_deletion": False,
        "notice": (
            "隔离只是同卷改名移动，不会增加该卷可用空间；它用于观察应用是否正常并保留恢复入口。"
            "只有后续单独审批永久删除隔离文件后，才会真正释放空间。"
        ),
    }


def execute_quarantine_plan(
    plan: dict,
    confirm: bool | str = False,
    manifest_path: str | None = None,
) -> dict:
    """Move exact approved candidates into same-volume quarantine; never permanently delete."""
    if confirm not in (True, CONFIRM_TOKEN):
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if plan.get("schema") != SCHEMA or not plan.get("plan_id"):
        raise ValueError("不支持的计划格式")
    if not plan.get("items"):
        return {"schema": RESULT_SCHEMA, "status": "NOOP", "moved": [], "failed": [],
                "permanent_deletion": False}

    roots = [Path(x).resolve(strict=True) for x in plan.get("approved_roots", [])]
    if not roots:
        raise ValueError("计划缺少批准源目录")
    qdir = Path(plan["quarantine_dir"])
    qdir.mkdir(parents=True, exist_ok=True)
    qdir = qdir.resolve(strict=True)
    if any(qdir == r or _is_within(qdir, r) or _is_within(r, qdir) for r in roots):
        raise ValueError("隔离目录与批准源目录存在包含关系，拒绝执行")

    manifest = Path(manifest_path) if manifest_path else qdir / f"manifest-{plan['plan_id']}.json"
    if manifest.exists():
        raise FileExistsError("隔离清单已存在；拒绝覆盖")
    result = {
        "schema": RESULT_SCHEMA, "plan_id": plan["plan_id"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "quarantine_dir": str(qdir), "manifest_path": str(manifest),
        "moved": [], "failed": [], "permanent_deletion": False,
        "space_reclaimed_bytes": 0,
        "space_note": "同卷隔离不会释放磁盘空间；仅永久删除经再次审批的隔离文件后才会释放。",
    }
    _write_json_atomic(manifest, result)

    for item in plan["items"]:
        source = Path(item["source"])
        try:
            approved_root = Path(item["approved_root"]).resolve(strict=True)
            if not any(approved_root == r for r in roots):
                raise ValueError("源目录不在计划批准根目录列表中")
            if not _is_within(source, approved_root):
                raise ValueError("源文件已超出批准目录")
            if not source.exists() or not source.is_file() or _is_reparse(source):
                raise ValueError("源文件不存在、类型已变化或属于重解析点")
            current = _identity(source)
            for key in ("size_bytes", "mtime_ns", "device", "inode", "nlink"):
                if current[key] != int(item[key]):
                    raise ValueError(f"源文件身份/属性发生变化：{key}")
            if current["nlink"] > 1:
                raise ValueError("硬链接文件不允许隔离")
            if source.resolve(strict=True).drive.casefold() != qdir.drive.casefold():
                raise ValueError("源文件与隔离目录不在同一卷")

            token = uuid.uuid4().hex
            destination = qdir / f"{token}__{source.name}"
            # Write-ahead intent permits recovery after an interrupted process.
            intent = {
                "source": str(source), "quarantined": str(destination),
                "size_bytes": current["size_bytes"], "status": "MOVING",
            }
            result["moved"].append(intent)
            _write_json_atomic(manifest, result)
            os.replace(source, destination)
            moved_stat = _identity(destination)
            if moved_stat["size_bytes"] != current["size_bytes"]:
                raise IOError("隔离后文件大小校验失败")
            intent["status"] = "QUARANTINED"
            intent["device"] = moved_stat["device"]
            intent["inode"] = moved_stat["inode"]
            _write_json_atomic(manifest, result)
        except Exception as exc:
            result["failed"].append({"source": str(source), "error": repr(exc)})
            _write_json_atomic(manifest, result)

    result["status"] = "COMPLETED" if not result["failed"] else "COMPLETED_WITH_ERRORS"
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    _write_json_atomic(manifest, result)
    return result


def restore_quarantined_files(
    moved_records: list[dict],
    confirm: bool | str = False,
) -> dict:
    if confirm not in (True, CONFIRM_TOKEN):
        raise PermissionError(f"恢复操作必须输入确认短语 {CONFIRM_TOKEN}")
    restored, failed = [], []
    for item in moved_records:
        if item.get("status") not in {"QUARANTINED", "MOVING"}:
            failed.append({"path": item.get("source", ""), "error": "记录状态不允许恢复"})
            continue
        source = Path(item["quarantined"])
        destination = Path(item["source"])
        try:
            if not source.exists() or not source.is_file() or _is_reparse(source):
                raise ValueError("隔离文件不存在或类型异常")
            if destination.exists():
                raise FileExistsError("原位置已有同名文件；为防止覆盖，停止恢复")
            if int(source.stat().st_size) != int(item["size_bytes"]):
                raise ValueError("隔离文件大小与清单不符，拒绝恢复")
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
            restored.append({"path": str(destination), "status": "RESTORED"})
        except Exception as exc:
            failed.append({"path": str(destination), "error": repr(exc)})
    return {"restored": restored, "failed": failed, "permanent_deletion": False}


def load_quarantine_manifest(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != RESULT_SCHEMA:
        raise ValueError("隔离清单版本不受支持")
    return data
