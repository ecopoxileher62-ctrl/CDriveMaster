"""Bootstrap self check for a fresh clone of the C Drive Master repository.

Another development machine should be able to clone the repository and confirm,
without any local state, that the complete work is recoverable: the source
tree, the tests, the acceptance harnesses, the evidence and the published
release artifacts.

Usage:
  python tools/acceptance/bootstrap_check.py [--with-tests]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

REQUIRED_DOCS = [
    "README.md",
    "START-HERE.md",
    "STATUS.md",
    "HANDOFF.md",
    "BACKUP-AND-HANDOFF.md",
    "CHANGELOG.md",
    "PROJECT_CHARTER.md",
    "DEVELOPMENT_RULES.md",
    "docs/ROADMAP.md",
    "SYNC-REPORT-2026-12-30.md",
    "docs/G8.2_DELIVERY_INDEX.md",
    "docs/G8.3_STAGE_REPORT.md",
]
REQUIRED_HARNESSES = [
    "tools/acceptance/l4_live_acceptance.py",
    "tools/acceptance/windows_installer_acceptance.py",
    "tools/acceptance/l4_standard_user_acceptance.ps1",
    "tools/acceptance/g83_high_impact_live_verification.ps1",
    "tools/acceptance/delivery_package_verification.py",
    "tools/acceptance/release_package_smoke.py",
    "tools/acceptance/capture_governance_panel.py",
    "tools/acceptance/g82_g83_isolated_acceptance.py",
    "tools/acceptance/gui_interaction_matrix.py",
    "tools/acceptance/code_signing_status.py",
    "tools/acceptance/release_package_smoke.py",
    "tools/acceptance/bootstrap_check.py",
]


def check(name: str, ok: bool, detail=None) -> dict:
    return {"name": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def skip(name: str, reason) -> dict:
    return {"name": name, "status": "SKIP", "detail": reason}


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=120)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-tests", action="store_true", help="also run the automated test suite")
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_BOOTSTRAP_CHECK.json"))
    args = parser.parse_args()

    checks: list[dict] = []
    version = ""
    try:
        import tomllib

        version = tomllib.load(open(REPO / "pyproject.toml", "rb"))["project"]["version"]
    except Exception as exc:
        checks.append(check("project metadata readable", False, repr(exc)))
    checks.append(check("project version readable", bool(version), version))

    missing_docs = [name for name in REQUIRED_DOCS if not (REPO / name).is_file()]
    checks.append(check("handoff documents present", not missing_docs, {"missing": missing_docs}))
    missing_harnesses = [name for name in REQUIRED_HARNESSES if not (REPO / name).is_file()]
    checks.append(check("acceptance harnesses present", not missing_harnesses, {"missing": missing_harnesses}))

    try:
        tracked = set(git("ls-files").stdout.splitlines())
        remote = set(git("ls-tree", "-r", "origin/main", "--name-only").stdout.splitlines())
        if not tracked:
            raise RuntimeError("git ls-files returned nothing")
        checks.append(check("local tree matches origin/main", tracked == remote, {
            "only_local": sorted(tracked - remote)[:10],
            "only_remote": sorted(remote - tracked)[:10],
            "tracked_files": len(tracked),
        }))
    except (OSError, RuntimeError) as exc:
        checks.append(skip("local tree matches origin/main", repr(exc)))

    release_dir = REPO / "release" / version
    checks.append(check("release artifacts present", release_dir.is_dir(), str(release_dir)))
    if release_dir.is_dir():
        names = sorted(path.name for path in release_dir.iterdir())
        checks.append(check("release contains installer, archive and manifest",
                             any(n.endswith("-Setup.exe") for n in names)
                             and any(n.endswith("-Portable.zip") for n in names)
                             and "SHA256SUMS.txt" in names, names))

    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    proc = subprocess.run([sys.executable, "-c", "import cdrivemaster.gui, cdrivemaster.analysis.restore_points, cdrivemaster.analysis.vss_storage"],
                          capture_output=True, text=True, env=env, timeout=120)
    checks.append(check("core modules import from this clone", proc.returncode == 0, proc.stderr[-400:]))

    if args.with_tests:
        proc = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"],
                              capture_output=True, text=True, env=env, timeout=3600)
        tail = (proc.stdout or "").strip().splitlines()[-3:]
        checks.append(check("automated test suite passes", proc.returncode == 0, {"tail": tail}))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["status"] == "PASS"),
            "failed": sum(1 for item in checks if item["status"] == "FAIL"),
            "skipped": sum(1 for item in checks if item["status"] == "SKIP"),
        },
        "checks": checks,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False))
    for item in checks:
        if item["status"] == "FAIL":
            print("FAIL:", item["name"], item["detail"])
        elif item["status"] == "SKIP":
            print("SKIP:", item["name"], item["detail"])
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
