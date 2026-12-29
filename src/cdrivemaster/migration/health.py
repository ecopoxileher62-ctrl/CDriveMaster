from __future__ import annotations

import os
from pathlib import Path


def verify_junction_readonly(link_path: str, expected_target: str) -> dict:
    """
    Read-only verification of an already-created directory junction.
    Does not create, delete, rename, or write any file.
    """
    link = Path(link_path)
    target = Path(expected_target)
    if os.name != "nt":
        return {"status": "UNSUPPORTED_PLATFORM", "verified": False}
    try:
        if not link.is_dir() or not target.is_dir():
            return {"status": "MISSING_PATH", "verified": False}
        resolved_link = link.resolve(strict=True)
        resolved_target = target.resolve(strict=True)
        same = os.path.normcase(str(resolved_link)) == os.path.normcase(str(resolved_target))
        return {
            "status": "VERIFIED" if same else "TARGET_MISMATCH",
            "verified": same,
            "link": str(link),
            "resolved_link": str(resolved_link),
            "expected_target": str(resolved_target),
            "read_only": True,
        }
    except OSError as exc:
        return {"status": "ERROR", "verified": False, "error": repr(exc)}


def verify_junction_write_probe(link_path: str, expected_target: str, confirm: bool = False) -> dict:
    """
    Optional explicit write probe. Creates a unique marker through the link,
    confirms it appears under target, then removes only that exact marker.
    Disabled unless confirm=True.
    """
    if not confirm:
        raise PermissionError("写入验证必须明确确认")
    link = Path(link_path)
    target = Path(expected_target)
    readonly = verify_junction_readonly(link_path, expected_target)
    if not readonly.get("verified"):
        return {"status": "LINK_NOT_VERIFIED", "verified": False}
    marker_name = f".cdm-write-probe-{os.getpid()}-{os.urandom(6).hex()}.tmp"
    via_link = link / marker_name
    via_target = target / marker_name
    payload = os.urandom(64)
    try:
        with via_link.open("xb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        visible = via_target.is_file() and via_target.read_bytes() == payload
        if not visible:
            return {"status": "WRITE_VERIFY_FAILED", "verified": False, "marker": str(via_target)}
        return {"status": "WRITE_VERIFIED", "verified": True}
    except Exception as exc:
        return {"status": "ERROR", "verified": False, "error": repr(exc)}
    finally:
        # Only remove the uniquely named marker created by this function.
        try:
            if via_target.is_file():
                via_target.unlink()
        except OSError:
            pass
