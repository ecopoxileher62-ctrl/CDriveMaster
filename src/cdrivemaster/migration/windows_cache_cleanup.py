from __future__ import annotations

import os
from pathlib import Path

from .cache_cleanup import build_cache_cleanup_plan, execute_cache_cleanup
from .restart_manager import check_directory_with_restart_manager


def _require_windows() -> None:
    if os.name != "nt":
        raise OSError("Windows 缓存清理协调器仅支持 Windows 10/11")


def _volume_id(path: Path) -> str:
    return path.drive.casefold()


def build_windows_cache_cleanup_plan(candidate: dict, backup_parent: str) -> dict:
    """Create a read-only plan wired to the native Windows Restart Manager."""
    _require_windows()
    return build_cache_cleanup_plan(
        candidate,
        backup_parent,
        process_check=check_directory_with_restart_manager,
        volume_id=_volume_id,
    )


def execute_windows_cache_cleanup(plan: dict, confirm: bool = False) -> dict:
    """Execute the explicitly confirmed Windows cache evacuation transaction."""
    _require_windows()
    return execute_cache_cleanup(
        plan,
        process_check=check_directory_with_restart_manager,
        confirm=confirm,
        volume_id=_volume_id,
    )
