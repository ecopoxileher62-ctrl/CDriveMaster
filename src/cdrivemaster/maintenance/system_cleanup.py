"""Journal and measure explicitly authorized Windows maintenance commands."""
from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import PureWindowsPath

from ..analysis.space_measurement import capture_volume_snapshot, compare_volume_snapshots
from ..system_change_journal import persist_system_change_record


def observed_system_root(system_root: str | None, free_space_reader=None) -> str:
    if system_root is not None:
        return system_root
    if os.name != "nt" and free_space_reader is not None:
        return "C:\\"  # Compatibility for injected test readers only.
    root = PureWindowsPath(os.environ.get("SystemRoot", ""))
    if not root.is_absolute() or len(root.drive) != 2 or root.drive[1] != ":":
        raise OSError("无法确认 Windows 系统卷，未执行维护")
    return root.anchor


def _read(path, reader):
    if reader is None:
        return capture_volume_snapshot(path)
    # Legacy injected readers have no verified volume identity.
    try:
        free = reader(path).free
        if type(free) is not int or free < 0:
            raise ValueError("invalid free space")
        return {"status": "SUCCEEDED", "free_bytes": free, "path": str(path)}
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {"status": "FAILED", "error": repr(exc), "path": str(path)}


def run_journaled_cleanup(*, operation, command, invoke, success, confirmation,
                          system_root=None, free_space_reader=None):
    root = observed_system_root(system_root, free_space_reader)
    before = _read(root, free_space_reader)
    if before.get("status") != "SUCCEEDED":
        raise OSError("维护前无法读取目标卷空间，未执行维护")
    before_state = {"captured_at": datetime.now(timezone.utc).isoformat(),
                    "system_root": str(root), "free_before_bytes": before["free_bytes"],
                    "volume_snapshot": before, "command": list(command)}
    details = {"requires_confirmation": confirmation, "reversible": False, "reset_base_used": False}
    journal = persist_system_change_record(operation=operation, phase="PREPARED", status="PENDING",
                                           before=before_state, details=details)
    if journal.get("persisted") is not True:
        raise OSError("维护前日志未保存，未执行维护")
    after = {}
    try:
        result = invoke()
    except (subprocess.TimeoutExpired, TimeoutError, OSError) as exc:
        status = "TIMEOUT_OR_STILL_RUNNING" if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)) else "LAUNCH_FAILED"
        result = {"command": list(command), "returncode": None, "stdout": "", "stderr": repr(exc)}
    else:
        status = "SUCCEEDED" if success(result) else "FAILED"
        after = _read(root, free_space_reader)
    measurement = compare_volume_snapshots(before, after)
    delta = measurement["verified_free_space_delta_bytes"]
    if free_space_reader is not None and after.get("status") == "SUCCEEDED":
        # Preserve the legacy reader contract, but do not attribute it to any drive.
        delta = after["free_bytes"] - before["free_bytes"]
    phase = ("COMPLETED" if status == "SUCCEEDED" else
             "INTERRUPTED" if status == "TIMEOUT_OR_STILL_RUNNING" else "NEEDS_REVIEW")
    final_state = {"free_after_bytes": after.get("free_bytes"), "measured_net_free_delta_bytes": delta,
                   "space_measurement": measurement, "returncode": result["returncode"],
                   "stdout": result["stdout"][-3000:], "stderr": result["stderr"][-2000:]}
    try:
        final = persist_system_change_record(operation=operation, phase=phase, status=status,
                                             before=before_state, after=final_state, details=details,
                                             record_id=journal["record_id"])
        persisted = final.get("persisted") is True
        journal_error = None if persisted else "最终日志未保存"
    except OSError as exc:
        # The command has already run. Never mislabel this as a launch failure.
        persisted, journal_error = False, repr(exc)
    return {**result, "status": status, "created_at": datetime.now(timezone.utc).isoformat(),
            "journal_path": journal["journal_path"],
            "journal_record_id": journal["record_id"], "journal_persisted": persisted,
            "journal_error": journal_error, "free_before_bytes": before["free_bytes"],
            "free_after_bytes": after.get("free_bytes"), "measured_net_free_delta_bytes": delta,
            "space_measurement": measurement,
            "measurement_scope": "系统卷可用空间净变化（不代表该命令单独释放的空间）"}
