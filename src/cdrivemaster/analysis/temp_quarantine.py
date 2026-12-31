from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

CONFIRM_TOKEN = "QUARANTINE_STALE_TEMP_FILES"
PREVIEW_SCHEMA = "cdrivemaster.stale-temp-preview.v1"
MANIFEST_SCHEMA = "cdrivemaster.stale-temp-quarantine-manifest.v1"


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return True
    return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)


def _is_within(path: Path, root: Path) -> bool:
    """Compare canonical filesystem paths, including Windows long/short aliases."""
    if (not path.is_absolute() or not root.is_absolute()
            or ".." in path.parts or ".." in root.parts):
        return False
    try:
        canonical_path = os.path.realpath(os.fspath(path))
        canonical_root = os.path.realpath(os.fspath(root))
        path_key = os.path.normcase(os.path.normpath(canonical_path))
        root_key = os.path.normcase(os.path.normpath(canonical_root))
        return path_key != root_key and os.path.commonpath([path_key, root_key]) == root_key
    except (OSError, ValueError):
        return False


def _reject_reparse_ancestors(path: Path) -> bool:
    if not path.is_absolute() or ".." in path.parts:
        return True
    current = path
    while True:
        try:
            st = current.lstat()
            if current.is_symlink() or int(getattr(st, "st_file_attributes", 0)) & 0x400:
                return True
        except FileNotFoundError:
            pass
        except OSError:
            return True
        if current.parent == current:
            return False
        current = current.parent


def _same_volume(source: Path, target_parent: Path) -> bool:
    try:
        return os.stat(source).st_dev == os.stat(target_parent).st_dev
    except OSError:
        return False


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Stream a file hash without loading the file into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def quarantine_stale_temp_files(
    preview: dict,
    quarantine_root: str | Path,
    confirmation: str = "",
    *,
    now: float | None = None,
) -> dict:
    """Move only unchanged previewed stale regular files to same-volume quarantine."""
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if preview.get("schema") != PREVIEW_SCHEMA:
        raise ValueError("临时文件预览格式无效")
    if preview.get("errors") or preview.get("truncated"):
        raise RuntimeError("扫描存在异常或不完整，拒绝隔离")
    raw_root = Path(preview["path"])
    if _reject_reparse_ancestors(raw_root):
        raise ValueError("源目录包含链接或异常路径")
    source_root = raw_root.resolve(strict=True)
    if not source_root.is_dir() or source_root.name.casefold() != "temp":
        raise ValueError("源目录不是有效的标准 Temp 目录")
    quarantine = Path(quarantine_root).expanduser().absolute()
    if quarantine.exists() and (_is_reparse(quarantine) or not quarantine.is_dir()):
        raise ValueError("隔离目录无效")
    quarantine_canonical = Path(os.path.realpath(os.fspath(quarantine)))
    if quarantine_canonical == source_root or _is_within(quarantine_canonical, source_root):
        raise ValueError("隔离目录不能位于待处理 Temp 目录内部")
    parent = quarantine.parent
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    if _reject_reparse_ancestors(parent) or not _same_volume(source_root, parent):
        raise ValueError("隔离目录父路径异常或不在同一磁盘卷")
    quarantine.mkdir(parents=True, exist_ok=True)
    if _reject_reparse_ancestors(quarantine) or not _same_volume(source_root, quarantine):
        raise ValueError("隔离目录创建后路径或卷校验失败")

    cutoff = float(preview["cutoff_epoch"])
    current = time.time() if now is None else float(now)
    batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    batch_root = quarantine / batch_id
    batch_root.mkdir()
    payload_root = batch_root / "payload"
    payload_root.mkdir()
    moved, failures, changed, moved_bytes = [], [], 0, 0
    try:
        for candidate in preview.get("candidates", []):
            raw_item = Path(candidate["path"])
            item = raw_item
            try:
                if not _is_within(raw_item, source_root) or _reject_reparse_ancestors(raw_item):
                    failures.append({"path": str(raw_item), "reason": "路径越界或链接/重解析点"})
                    continue
                item = raw_item.resolve(strict=True)
                if not _is_within(item, source_root) or _reject_reparse_ancestors(item):
                    failures.append({"path": str(raw_item), "reason": "规范化后路径越界或链接/重解析点"})
                    continue
                st = item.stat(follow_symlinks=False)
                if not item.is_file() or st.st_mtime > cutoff or st.st_mtime > current:
                    changed += 1
                    continue
                if int(st.st_size) != int(candidate["size_bytes"]) or float(st.st_mtime) != float(candidate["mtime"]):
                    changed += 1
                    continue
                # Hash before the move, then re-stat to narrow the TOCTOU window.
                source_sha256 = _sha256_file(item)
                fresh = item.stat(follow_symlinks=False)
                if (int(fresh.st_size) != int(st.st_size)
                        or float(fresh.st_mtime) != float(st.st_mtime)
                        or _reject_reparse_ancestors(item)):
                    changed += 1
                    continue
                relative = item.relative_to(source_root)
                destination = payload_root / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                if os.path.lexists(destination) or _reject_reparse_ancestors(destination.parent):
                    failures.append({"path": str(item), "reason": "隔离目标冲突或路径异常"})
                    continue
                os.replace(item, destination)
                # Record the move before any fallible post-move verification.
                moved.append({
                    "original_path": str(item),
                    "quarantined_path": str(destination),
                    "relative_path": str(relative),
                    "size_bytes": int(st.st_size),
                    "mtime": float(st.st_mtime),
                    "sha256": source_sha256,
                })
                moved_bytes += int(st.st_size)
                try:
                    stored_sha256 = _sha256_file(destination)
                except OSError as exc:
                    failures.append({"path": str(item), "reason": f"隔离后读取失败，保留恢复记录：{exc!r}"})
                    continue
                if stored_sha256 != source_sha256:
                    if not os.path.lexists(item) and not _reject_reparse_ancestors(item.parent):
                        item.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(destination, item)
                        moved.pop()
                        moved_bytes -= int(st.st_size)
                    failures.append({"path": str(item), "reason": "隔离后 SHA-256 校验失败，未回滚的文件保留恢复记录"})
                    continue
            except FileNotFoundError:
                changed += 1
            except OSError as exc:
                failures.append({"path": str(item), "reason": repr(exc)})

        manifest = {
            "schema": MANIFEST_SCHEMA,
            "batch_id": batch_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_root": str(source_root),
            "quarantine_root": str(quarantine),
            "moved_files": moved,
        }
        manifest_path = batch_root / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        for entry in reversed(moved):
            try:
                original = Path(entry["original_path"])
                stored = Path(entry["quarantined_path"])
                if (stored.exists() and not os.path.lexists(original)
                        and not _reject_reparse_ancestors(stored)
                        and not _reject_reparse_ancestors(original.parent)):
                    original.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(stored, original)
            except OSError:
                pass
        raise

    return {
        "schema": "cdrivemaster.stale-temp-quarantine-result.v1",
        "status": "SUCCEEDED" if not failures and not changed else "PARTIAL" if moved else "NO_FILES_MOVED",
        "batch_id": batch_id,
        "manifest_path": str(manifest_path),
        "moved_file_count": len(moved),
        "moved_logical_bytes": moved_bytes,
        "changed_or_missing_count": changed,
        "failed_count": len(failures),
        "failures": failures[:200],
        "source_directories_preserved": True,
        "permanent_deletion_performed": False,
        "actual_free_space_delta_bytes": 0,
        "notice": "文件仅移动到同卷隔离区，仍占用同一磁盘空间；可恢复，不代表已释放空间。",
    }


def restore_stale_temp_quarantine(manifest_path: str | Path, confirmation: str = "") -> dict:
    if confirmation != "RESTORE_STALE_TEMP_FILES":
        raise PermissionError("必须输入确认短语 RESTORE_STALE_TEMP_FILES")
    raw_manifest = Path(manifest_path).absolute()
    if _reject_reparse_ancestors(raw_manifest):
        raise ValueError("隔离清单路径异常")
    manifest_file = raw_manifest.resolve(strict=True)
    if _reject_reparse_ancestors(manifest_file) or not manifest_file.is_file():
        raise ValueError("隔离清单路径无效")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise ValueError("隔离清单版本无效")
    batch_root = manifest_file.parent
    restored, conflicts, failures = 0, [], []
    for entry in reversed(manifest.get("moved_files", [])):
        stored = Path(entry["quarantined_path"])
        original = Path(entry["original_path"])
        try:
            if not _is_within(stored, batch_root) or stored == manifest_file or _reject_reparse_ancestors(stored):
                failures.append({"path": str(stored), "reason": "隔离路径越界或异常"})
                continue
            if not _is_within(original, Path(manifest["source_root"])) or _reject_reparse_ancestors(original.parent):
                failures.append({"path": str(original), "reason": "原路径越界或异常"})
                continue
            if os.path.lexists(original):
                conflicts.append(str(original))
                continue
            if not stored.is_file():
                failures.append({"path": str(stored), "reason": "隔离文件不存在或不是普通文件"})
                continue
            expected_size = entry.get("size_bytes")
            if expected_size is not None and int(stored.stat(follow_symlinks=False).st_size) != int(expected_size):
                failures.append({"path": str(stored), "reason": "隔离文件大小与清单不一致，拒绝恢复"})
                continue
            expected_hash = entry.get("sha256")
            if expected_hash:
                actual_hash = _sha256_file(stored)
                if actual_hash.casefold() != str(expected_hash).casefold():
                    failures.append({"path": str(stored), "reason": "SHA-256 校验失败，隔离文件可能已变化，拒绝恢复"})
                    continue
            original.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stored, original)
            restored += 1
        except OSError as exc:
            failures.append({"path": str(stored), "reason": repr(exc)})
    return {
        "schema": "cdrivemaster.stale-temp-quarantine-restore.v1",
        "status": "RESTORED" if not conflicts and not failures else "PARTIAL",
        "restored_file_count": restored,
        "conflicts": conflicts,
        "failures": failures,
        "note": "恢复时不覆盖后来创建的同名文件。",
    }
