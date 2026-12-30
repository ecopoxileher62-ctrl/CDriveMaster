"""Report the real code signing state of the shipped artifacts.

The script never claims a signature that does not exist.  It reports the
Authenticode status, the signer subject and the timestamp certificate exactly
as Windows sees them, and records whether the signing toolchain is ready for a
future signed build.

Usage:
  python tools/acceptance/code_signing_status.py [--output report.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pe_certificate_table(path: Path) -> dict:
    """Read the PE certificate directory directly (no PowerShell dependency)."""
    try:
        with path.open("rb") as handle:
            data = handle.read(1024 * 1024)
        if data[:2] != b"MZ":
            return {"signed": False, "error": "not a PE file"}
        pe_offset = int.from_bytes(data[0x3C:0x40], "little")
        if data[pe_offset:pe_offset + 4] != b"PE\x00\x00":
            return {"signed": False, "error": "invalid PE signature"}
        optional_header = pe_offset + 24
        magic = int.from_bytes(data[optional_header:optional_header + 2], "little")
        directory_offset = optional_header + (112 if magic == 0x20B else 96)
        entry = directory_offset + 4 * 8  # IMAGE_DIRECTORY_ENTRY_SECURITY
        address = int.from_bytes(data[entry:entry + 4], "little")
        size = int.from_bytes(data[entry + 4:entry + 8], "little")
        return {"signed": bool(address and size), "certificate_offset": address, "certificate_size": size}
    except Exception as exc:
        return {"signed": False, "error": repr(exc)}


def signature_info(path: Path) -> dict:
    pe = pe_certificate_table(path)
    info = {
        "status": "Signed" if pe.get("signed") else "NotSigned",
        "status_message": "Authenticode certificate table present" if pe.get("signed") else "No Authenticode certificate table",
        "certificate_size": pe.get("certificate_size"),
    }
    script = (
        "$s = Get-AuthenticodeSignature -FilePath '" + str(path).replace("'", "''") + "'; "
        "[ordered]@{ status = [string]$s.Status; "
        "subject = if ($s.SignerCertificate) { $s.SignerCertificate.Subject } else { $null }; "
        "not_after = if ($s.SignerCertificate) { $s.SignerCertificate.NotAfter.ToString('s') } else { $null }; "
        "timestamp_subject = if ($s.TimeStamperCertificate) { $s.TimeStamperCertificate.Subject } else { $null } "
        "} | ConvertTo-Json -Compress"
    )
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
    )
    try:
        detail = json.loads((proc.stdout or "").strip() or "{}")
    except json.JSONDecodeError:
        detail = {}
    if detail.get("status") in ("Valid", "NotSigned", "HashMismatch", "UnknownError"):
        info["authenticode_status"] = detail.get("status")
        info["subject"] = detail.get("subject")
        info["not_after"] = detail.get("not_after")
        info["timestamp_subject"] = detail.get("timestamp_subject")
    else:
        info["authenticode_status"] = "UNAVAILABLE"
        info["authenticode_note"] = "Get-AuthenticodeSignature could not run in this session; the PE certificate table was used instead."
    return info


def signtool_state() -> dict:
    probe = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "$cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue; "
         "if ($cmd) { $cmd.Source } else { "
         "$sdk = Get-ChildItem \"${env:ProgramFiles(x86)}\\Windows Kits\\10\\bin\" -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue | "
         "Sort-Object FullName -Descending | Select-Object -First 1; "
         "if ($sdk) { $sdk.FullName } else { 'NOT_FOUND' } }"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
    )
    tool = (probe.stdout or "").strip()
    return {
        "signtool": tool,
        "ready": bool(tool) and tool != "NOT_FOUND",
        "note": "A signed build needs a code signing certificate (PFX) with a public trust chain.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.3_CODE_SIGNING_STATUS.json"))
    args = parser.parse_args()

    version = re.search(r'^version = "([^"]+)"$', (REPO / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    release_dir = REPO / "release" / version
    targets: list[Path] = []
    for candidate in (
        release_dir / f"CDriveMaster-{version}-Windows-x64-Setup.exe",
        REPO / "dist" / "CDriveMaster" / "CDriveMaster.exe",
        REPO / "dist" / "CDriveMaster-CleanupCenter" / "CDriveMaster-CleanupCenter.exe",
    ):
        if candidate.is_file():
            targets.append(candidate)

    artifacts = []
    for target in targets:
        info = signature_info(target)
        info.update({
            "path": str(target),
            "size_bytes": target.stat().st_size,
            "sha256": sha256(target),
        })
        artifacts.append(info)

    signed = [item for item in artifacts if item.get("status") == "Valid"]
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": version,
        "toolchain": signtool_state(),
        "artifacts": artifacts,
        "signed_count": len(signed),
        "all_signed": bool(artifacts) and len(signed) == len(artifacts),
        "release_ready": bool(artifacts) and len(signed) == len(artifacts),
        "notice": (
            "All artifacts carry a valid, timestamped Authenticode signature."
            if artifacts and len(signed) == len(artifacts) else
            "Artifacts are unsigned. The build script supports -SignPfx to sign and verify "
            "them, but a certificate must be supplied; unsigned status is reported as is."
        ),
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "signed": payload["signed_count"],
        "total": len(artifacts),
        "signtool_ready": payload["toolchain"]["ready"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
