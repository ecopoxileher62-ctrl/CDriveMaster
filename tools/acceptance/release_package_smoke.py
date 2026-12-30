"""Restore and smoke test the published release artifacts from a clean clone.

This proves that another development machine can recover the complete build
from GitHub alone: the manifest is verified, the portable archive is expanded
and both shipped executables are started.

Usage:
  python tools/acceptance/release_package_smoke.py [--release-dir release/0.10.5]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(name: str, ok: bool, detail=None) -> dict:
    return {"name": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def start_and_wait(exe: Path, seconds: int = 6) -> dict:
    proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        time.sleep(seconds)
        alive = proc.poll() is None
        return {"alive_after_seconds": seconds if alive else 0, "exit_code": proc.poll()}
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--release-dir", default=None)
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_RELEASE_PACKAGE_SMOKE.json"))
    args = parser.parse_args()

    version = re.search(r'^version = "([^"]+)"$', (REPO / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    release_dir = Path(args.release_dir) if args.release_dir else REPO / "release" / version
    checks: list[dict] = []
    evidence: dict = {"release_dir": str(release_dir), "version": version}

    checks.append(check("release directory present", release_dir.is_dir(), str(release_dir)))
    sums = release_dir / "SHA256SUMS.txt"
    checks.append(check("SHA-256 manifest present", sums.is_file(), str(sums)))

    manifest: dict[str, str] = {}
    if sums.is_file():
        for line in sums.read_text(encoding="utf-8").splitlines():
            digest, _, name = line.strip().partition(" ")
            if digest and name:
                manifest[Path(name.strip().lstrip("*")).name] = digest.lower()
    checks.append(check("manifest carries full length digests",
                         bool(manifest) and all(len(d) == 64 for d in manifest.values()),
                         manifest))

    for name, digest in manifest.items():
        artifact = release_dir / name
        actual = sha256(artifact) if artifact.is_file() else None
        checks.append(check(f"published artifact matches the manifest: {name}", actual == digest,
                             {"expected": digest, "actual": actual,
                              "size_bytes": artifact.stat().st_size if artifact.is_file() else None}))

    setup = release_dir / f"CDriveMaster-{version}-Windows-x64-Setup.exe"
    portable = release_dir / f"CDriveMaster-{version}-Windows-x64-Portable.zip"
    checks.append(check("installer published", setup.is_file(), str(setup)))
    checks.append(check("portable archive published", portable.is_file(), str(portable)))
    if setup.is_file():
        head = setup.read_bytes()[:2]
        checks.append(check("installer is a Windows executable", head == b"MZ", head.decode("latin-1", "replace")))

    if portable.is_file():
        with tempfile.TemporaryDirectory(prefix="CDM-RELEASE-SMOKE-") as temp_dir:
            with zipfile.ZipFile(portable) as archive:
                bad = archive.testzip()
                archive.extractall(temp_dir)
            checks.append(check("portable archive integrity", bad is None, {"first_bad_entry": bad}))
            root = Path(temp_dir)
            main_exe = next(root.rglob("CDriveMaster.exe"), None)
            center_exe = next(root.rglob("CDriveMaster-CleanupCenter.exe"), None)
            checks.append(check("main executable restored", main_exe is not None, str(main_exe)))
            checks.append(check("cleanup center restored", center_exe is not None, str(center_exe)))
            if main_exe is not None:
                smoke = start_and_wait(main_exe)
                evidence["main_smoke"] = smoke
                checks.append(check("restored main executable starts", smoke["alive_after_seconds"] > 0, smoke))
            if center_exe is not None:
                smoke = start_and_wait(center_exe)
                evidence["cleanup_center_smoke"] = smoke
                checks.append(check("restored cleanup center starts", smoke["alive_after_seconds"] > 0, smoke))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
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
