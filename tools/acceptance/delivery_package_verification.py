"""Delivery package verification for the C Drive Master release artifacts.

Runs against a clean clone: it proves that another development machine can
restore the source tree, re-verify the published artifacts and confirm that
the version numbers agree across the project, the installer script and the
published file names.

Usage:
  python tools/acceptance/delivery_package_verification.py [--output report.json]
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
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RELEASE_ROOT = REPO / "release"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def project_version() -> str:
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"$', text, re.M)
    return match.group(1) if match else ""


def installer_version() -> str:
    text = (REPO / "packaging" / "windows" / "CDriveMaster.iss").read_text(encoding="utf-8")
    match = re.search(r'#define AppVersion "([^"]+)"', text)
    return match.group(1) if match else ""


def check(name: str, ok: bool, detail=None) -> dict:
    return {"name": name, "status": "PASS" if ok else "FAIL", "detail": detail}


def windows_file_version(path: Path) -> str:
    """Read the Win32 fixed version resource of an executable (empty when absent)."""
    import ctypes
    from ctypes import wintypes

    if os.name != "nt":
        return ""
    try:
        version = ctypes.windll.version

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", ctypes.c_uint32), ("dwStrucVersion", ctypes.c_uint32),
                ("dwFileVersionMS", ctypes.c_uint32), ("dwFileVersionLS", ctypes.c_uint32),
                ("dwProductVersionMS", ctypes.c_uint32), ("dwProductVersionLS", ctypes.c_uint32),
                ("dwFileFlagsMask", ctypes.c_uint32), ("dwFileFlags", ctypes.c_uint32),
                ("dwFileOS", ctypes.c_uint32), ("dwFileType", ctypes.c_uint32),
                ("dwFileSubtype", ctypes.c_uint32), ("dwFileDateMS", ctypes.c_uint32),
                ("dwFileDateLS", ctypes.c_uint32),
            ]

        size = version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return ""
        buffer = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(str(path), 0, size, buffer):
            return ""
        pointer = ctypes.c_void_p()
        length = wintypes.UINT()
        if not version.VerQueryValueW(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)):
            return ""
        info = VS_FIXEDFILEINFO()
        ctypes.memmove(ctypes.byref(info), pointer, ctypes.sizeof(VS_FIXEDFILEINFO))
        return (
            f"{info.dwFileVersionMS >> 16}.{info.dwFileVersionMS & 0xFFFF}."
            f"{info.dwFileVersionLS >> 16}.{info.dwFileVersionLS & 0xFFFF}"
        )
    except Exception:
        return ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_DELIVERY_PACKAGE_VERIFICATION.json"))
    args = parser.parse_args()

    version = project_version()
    checks: list[dict] = []
    checks.append(check("project version is readable", bool(version), version))
    checks.append(check("installer version matches project", installer_version() == version, {
        "installer": installer_version(), "project": version,
    }))

    release_dir = RELEASE_ROOT / version
    checks.append(check("release directory exists for the current version", release_dir.is_dir(), str(release_dir)))
    if not release_dir.is_dir():
        _write(args.output, checks, {})
        print(json.dumps({"passed": 0, "failed": len(checks)}))
        return 1

    sums_path = release_dir / "SHA256SUMS.txt"
    checks.append(check("SHA-256 manifest exists", sums_path.is_file(), str(sums_path)))

    manifest: dict[str, str] = {}
    if sums_path.is_file():
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            digest, _, name = line.partition(" ")
            manifest[Path(name.strip().lstrip("*")).name] = digest.strip().lower()

    checks.append(check("manifest holds full length digests", all(len(d) == 64 for d in manifest.values()),
                         {name: digest for name, digest in manifest.items()}))

    artifacts = sorted(path for path in release_dir.iterdir() if path.suffix.lower() in (".exe", ".zip"))
    checks.append(check("release contains an installer and a portable archive",
                         any(p.name.endswith("-Setup.exe") for p in artifacts)
                         and any(p.name.endswith("-Portable.zip") for p in artifacts),
                         [p.name for p in artifacts]))

    for artifact in artifacts:
        digest = sha256(artifact)
        expected = manifest.get(artifact.name)
        checks.append(check(f"artifact matches manifest: {artifact.name}", expected == digest, {
            "expected": expected, "actual": digest, "size_bytes": artifact.stat().st_size,
        }))
        checks.append(check(f"artifact name carries the current version: {artifact.name}",
                            version in artifact.name, {"expected_version": version}))

    setup = next((p for p in artifacts if p.name.endswith("-Setup.exe")), None)
    portable = next((p for p in artifacts if p.name.endswith("-Portable.zip")), None)

    if portable is not None:
        try:
            with zipfile.ZipFile(portable) as archive:
                names = archive.namelist()
                bad = archive.testzip()
            checks.append(check("portable archive integrity", bad is None, {"first_bad_entry": bad}))
            checks.append(check("portable archive contains both executables",
                                any(n.endswith("CDriveMaster.exe") for n in names)
                                and any(n.endswith("CDriveMaster-CleanupCenter.exe") for n in names),
                                {"entries": len(names)}))
            with tempfile.TemporaryDirectory() as temp_dir:
                with zipfile.ZipFile(portable) as archive:
                    member = next((n for n in names if n.endswith("CDriveMaster.exe")), None)
                    if member:
                        archive.extract(member, temp_dir)
                        resource_version = windows_file_version(Path(temp_dir) / member)
                checks.append(check("executable version resource matches the project version",
                                    bool(resource_version) and resource_version.startswith(version + "."),
                                    {"resource": resource_version, "project": version}))
        except zipfile.BadZipFile as exc:
            checks.append(check("portable archive integrity", False, repr(exc)))

    if setup is not None:
        header = setup.read_bytes()[:2]
        checks.append(check("installer is a Windows executable", header == b"MZ", {"header": header.decode("latin-1", "replace")}))

    try:
        proc = subprocess.run(
            [sys.executable, "-c", "import cdrivemaster, sys; sys.exit(0)"],
            capture_output=True, text=True, timeout=60,
            env={**__import__("os").environ, "PYTHONPATH": str(REPO / "src")},
        )
        checks.append(check("source tree imports from this clone", proc.returncode == 0, {
            "stderr": proc.stderr[-500:],
        }))
    except Exception as exc:
        checks.append(check("source tree imports from this clone", False, repr(exc)))

    _write(args.output, checks, {"version": version, "release_dir": str(release_dir)})
    passed = sum(1 for item in checks if item["status"] == "PASS")
    print(json.dumps({"passed": passed, "failed": len(checks) - passed}, ensure_ascii=False))
    for item in checks:
        if item["status"] != "PASS":
            print("FAIL:", item["name"], item["detail"])
    return 0 if passed == len(checks) else 1


def _write(path: str, checks: list[dict], extra: dict) -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total": len(checks),
            "passed": sum(1 for item in checks if item["status"] == "PASS"),
            "failed": sum(1 for item in checks if item["status"] != "PASS"),
        },
        "checks": checks,
        **extra,
    }
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
