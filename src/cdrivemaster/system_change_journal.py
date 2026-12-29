"""Durable audit journal for explicitly confirmed Windows system changes."""
from __future__ import annotations

import json
import hashlib
import os
import uuid
from datetime import datetime, timezone

JOURNAL_SCHEMA = "cdrivemaster.system-change-journal.v1"


def _journal_directory() -> str:
    return os.path.join(os.path.expanduser("~"), ".cdrivemaster", "system-change-journal")


def persist_system_change_record(
    *,
    operation: str,
    phase: str,
    status: str,
    before: dict,
    after: dict | None = None,
    details: dict | None = None,
    record_id: str | None = None,
) -> dict:
    """Atomically persist an operation record; raises on failure (fail closed)."""
    directory = _journal_directory()
    os.makedirs(directory, exist_ok=True)
    identifier = record_id or uuid.uuid4().hex
    path = os.path.join(directory, f"{identifier}.json")
    record = {
        "schema": JOURNAL_SCHEMA,
        "record_id": identifier,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "operation": operation,
        "phase": phase,
        "status": status,
        "before": before,
        "after": after,
        "details": details or {},
    }
    canonical = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    record["integrity"] = {
        "algorithm": "sha256",
        "digest": hashlib.sha256(canonical).hexdigest(),
        "scope": "record_without_integrity_field",
    }
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    return {"record_id": identifier, "journal_path": path, "persisted": os.path.isfile(path)}


def read_system_change_record(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as stream:
        record = json.load(stream)
    if record.get("schema") != JOURNAL_SCHEMA:
        raise ValueError("系统变更日志格式不受支持")
    return record


def verify_system_change_record(record: dict) -> dict:
    """Verify accidental-corruption checksum; this is not a signature against tampering."""
    integrity = record.get("integrity")
    if not isinstance(integrity, dict):
        return {"status": "LEGACY_UNSEALED", "verified": False,
                "notice": "旧版日志没有完整性摘要，内容可读取但无法校验。"}
    if integrity.get("algorithm") != "sha256":
        return {"status": "UNSUPPORTED_CHECKSUM", "verified": False,
                "notice": "日志使用未知摘要算法。"}
    payload = dict(record)
    payload.pop("integrity", None)
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    actual = hashlib.sha256(canonical).hexdigest()
    expected = str(integrity.get("digest", ""))
    valid = bool(expected) and actual == expected
    return {
        "status": "INTEGRITY_OK" if valid else "INTEGRITY_MISMATCH",
        "verified": valid,
        "notice": "摘要匹配，可检测常见意外损坏；不构成防恶意篡改的数字签名。" if valid
                  else "摘要不匹配，日志可能已损坏或被修改；请勿依赖其恢复信息。",
    }


def list_system_change_records(limit: int = 200) -> list[dict]:
    """Load newest records without changing them; malformed records remain visible as errors."""
    directory = _journal_directory()
    if not os.path.isdir(directory):
        return []
    paths = []
    for name in os.listdir(directory):
        if name.lower().endswith(".json"):
            path = os.path.join(directory, name)
            try:
                paths.append((os.path.getmtime(path), path))
            except OSError:
                continue
    paths.sort(reverse=True)
    records = []
    for _, path in paths[:max(1, min(int(limit), 1000))]:
        try:
            record = read_system_change_record(path)
            record["_source_path"] = path
            record["_integrity"] = verify_system_change_record(record)
            records.append(record)
        except Exception as exc:
            records.append({
                "schema": JOURNAL_SCHEMA,
                "record_id": os.path.basename(path),
                "operation": "未知/损坏记录",
                "phase": "UNKNOWN",
                "status": "CORRUPT",
                "_source_path": path,
                "_integrity": {"status": "CORRUPT", "verified": False, "notice": repr(exc)},
            })
    return records
