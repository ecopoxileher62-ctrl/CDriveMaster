from __future__ import annotations

from pathlib import Path
from typing import Callable

from .activation import activate_with_provider
from .junction_provider import create_directory_junction
from .restart_manager import check_directory_with_restart_manager


def activate_verified_migration(
    activation_plan: dict,
    application_health_check: Callable[[Path, Path], dict],
    confirm: bool = False,
) -> dict:
    """
    Narrow coordinator for a verified staged migration.

    Deliberately not exposed through GUI/CLI yet. It uses Restart Manager and
    the native Junction provider, but still requires an app-specific health
    callback. Any unknown/incomplete process scan blocks activation.
    """
    if not confirm:
        raise PermissionError("必须明确确认迁移切换")
    if application_health_check is None:
        raise RuntimeError("缺少应用级健康检查，拒绝迁移")

    def process_check(source: str) -> dict:
        return check_directory_with_restart_manager(source)

    def junction_creator(link: Path, target: Path) -> dict:
        return create_directory_junction(link, target)

    result = activate_with_provider(
        activation_plan,
        junction_creator=junction_creator,
        process_check=process_check,
        application_health_check=application_health_check,
        confirm=True,
    )
    result["automatic_cleanup_performed"] = False
    result["original_backup_retained"] = True
    result["space_reclaimed_claimed"] = False
    result["notice"] = (
        "本协调器只负责受控切换；原目录备份仍保留在源卷，因此不能把切换成功等同于"
        "C 盘空间已释放。备份转存、保留期和二次删除审批尚未开放。"
    )
    return result
