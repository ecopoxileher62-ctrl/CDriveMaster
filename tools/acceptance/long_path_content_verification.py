"""Long path content read/hash/copy verification on the live machine.

The directory walk and the size accounting already work above MAX_PATH.  This
script closes the remaining gap: it verifies that file content can be read,
hashed and copied below a 260 character path with ``LongPathsEnabled=0``.

Usage:
  python tools/acceptance/long_path_content_verification.py [--output report.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from cdrivemaster.analysis.duplicates import find_exact_duplicates
from cdrivemaster.platform_stat import entry_stat
from cdrivemaster.windows_paths import ensure_directory, extended_path, scandir_entries, stat_path


def check(name: str, ok: bool, detail=None) -> dict:
    return {"name": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def build_long_tree(base: Path) -> tuple[Path, dict[str, str]]:
    deep = base
    for index in range(14):
        deep = deep / f"segment{index:02d}_padding_padding_padding_padding"
    target_dir = deep / "leaf_padding_padding_padding_padding_padding_padding"
    ensure_directory(target_dir)
    payloads = {}
    unique = os.urandom(256 * 1024)
    duplicate = os.urandom(256 * 1024)
    plan = [
        ("blob0.bin", unique),
        ("blob1.bin", duplicate),
        ("blob2.bin", duplicate),
    ]
    for name, payload in plan:
        with open(extended_path(target_dir / name), "wb") as handle:
            handle.write(payload)
        payloads[name] = hashlib.sha256(payload).hexdigest()
    return target_dir, payloads


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_LONG_PATH_CONTENT_VERIFICATION.json"))
    args = parser.parse_args()

    checks: list[dict] = []
    evidence: dict = {"long_paths_enabled": None}
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem"
        ) as key:
            evidence["long_paths_enabled"] = bool(winreg.QueryValueEx(key, "LongPathsEnabled")[0])
    except Exception as exc:
        evidence["long_paths_enabled_error"] = repr(exc)

    base = Path(tempfile.gettempdir()) / f"CDM-LONGPATH-{os.urandom(4).hex()}"
    try:
        target_dir, payloads = build_long_tree(base)
        sample = target_dir / "blob0.bin"
        evidence["path_length"] = len(str(sample))
        checks.append(check("path exceeds MAX_PATH", evidence["path_length"] > 260, evidence["path_length"]))

        try:
            size = stat_path(sample).st_size
            checks.append(check("extended path stat reads the file", size == 256 * 1024, {"size": size}))
        except OSError as exc:
            checks.append(check("extended path stat reads the file", False, repr(exc)))

        try:
            plain = os.stat(str(sample)).st_size
            checks.append(check("plain Win32 path still fails as documented", False, {"size": plain}))
        except OSError as exc:
            checks.append(check("plain Win32 path fails without the extended prefix", True, repr(exc)))

        try:
            with open(extended_path(sample), "rb") as handle:
                digest = hashlib.sha256(handle.read()).hexdigest()
            checks.append(check("content read and hash match", digest == payloads["blob0.bin"],
                                {"expected": payloads["blob0.bin"], "actual": digest}))
        except OSError as exc:
            checks.append(check("content read and hash match", False, repr(exc)))

        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                copy_target = Path(temp_dir) / "copied.bin"
                shutil.copy2(extended_path(sample), str(copy_target))
                copied = hashlib.sha256(copy_target.read_bytes()).hexdigest()
            checks.append(check("copy out of the long path keeps the content", copied == payloads["blob0.bin"],
                                {"expected": payloads["blob0.bin"], "actual": copied}))
        except OSError as exc:
            checks.append(check("copy out of the long path keeps the content", False, repr(exc)))

        try:
            entries = scandir_entries(target_dir)
            sizes = {entry.name: int(entry_stat(entry).st_size) for entry in entries}
            checks.append(check("directory walk reports every long path file", len(sizes) == len(payloads), sizes))
        except OSError as exc:
            checks.append(check("directory walk reports every long path file", False, repr(exc)))

        try:
            report = find_exact_duplicates([str(target_dir)], extensions=[".bin"], min_size_bytes=1024)
            groups = report.get("duplicate_groups") or []
            checks.append(check("duplicate detection works on long paths", len(groups) >= 1,
                                {"groups": len(groups), "hash_errors": report.get("hash_errors")}))
        except Exception as exc:
            checks.append(check("duplicate detection works on long paths", False, repr(exc)))
    finally:
        shutil.rmtree(extended_path(base), ignore_errors=True)

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "evidence_level": "L4 live, real long path below MAX_PATH on this machine",
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["status"] == "PASS"),
            "failed": sum(1 for item in checks if item["status"] != "PASS"),
        },
        "checks": checks,
        "evidence": evidence,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    for item in checks:
        if item["status"] != "PASS":
            print("FAIL:", item["name"], item["detail"])
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
