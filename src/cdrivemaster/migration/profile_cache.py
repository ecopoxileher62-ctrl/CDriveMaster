from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from .profiles import discover_migration_profiles
from .staging import build_migration_plan

ALLOWED_CATEGORIES = {
    "regenerable_media_cache",
    "browser_rebuildable_cache",
    "developer_package_cache",
}
PLAN_SCHEMA = "cdrivemaster.application-cache-migration-review.v1"


def list_migratable_cache_profiles(*, home=None, env=None) -> dict:
    """Return a strict allow-listed inventory of known regenerable cache paths."""
    report = discover_migration_profiles(home=home, env=env)
    candidates = []
    for item in report.get("candidates", []):
        category = item.get("category")
        raw_path = Path(str(item.get("path", "")))
        if category not in ALLOWED_CATEGORIES:
            continue
        if not raw_path.is_absolute() or not raw_path.exists() or not raw_path.is_dir():
            continue
        # Keep this inventory narrow: known cache leaf names only.
        leaf = raw_path.name.casefold()
        allowed_leaf_names = {
            "cache", "code cache", "gpucache", "cache2",
            "media cache", "media cache files",
        }
        if leaf not in allowed_leaf_names:
            continue
        candidates.append({
            "application": str(item.get("application", "")),
            "category": category,
            "path": str(raw_path),
            "risk": str(item.get("risk", "UNKNOWN")),
            "notes": str(item.get("notes", "")),
            "automatic_migration_enabled": False,
            "execution_enabled": False,
        })
    return {
        "schema": "cdrivemaster.migratable-cache-profiles.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "notice": "只列出明确识别的可再生成缓存目录；浏览器真实配置、Cookie、密码、历史、书签和应用数据库均不在范围内。",
    }


def build_profile_cache_migration_review(
    profile: dict,
    target_parent: str | Path,
    *,
    min_free_margin_bytes: int = 512 * 1024 * 1024,
) -> dict:
    """Preflight one discovered cache profile for cross-volume staging; no copy or switch."""
    if profile.get("category") not in ALLOWED_CATEGORIES:
        raise ValueError("该应用数据类别不在允许的缓存迁移范围内")
    if profile.get("automatic_migration_enabled") is not False:
        raise ValueError("仅接受默认关闭自动迁移的只读发现记录")
    if profile.get("execution_enabled") is not False:
        raise ValueError("应用缓存迁移执行权限必须保持关闭")
    source_raw = Path(str(profile.get("path", ""))).absolute()
    if not source_raw.exists() or source_raw.is_symlink():
        raise ValueError("缓存源路径不存在或为符号链接")
    source = source_raw.resolve(strict=True)
    allowed_leaf_names = {
        "cache", "code cache", "gpucache", "cache2",
        "media cache", "media cache files",
    }
    if source.name.casefold() not in allowed_leaf_names:
        raise ValueError("源目录不是允许的缓存叶目录，拒绝迁移")
    if not source.is_dir():
        raise ValueError("缓存源必须是目录")
    # The existing staging engine inventories files, rejects links and validates target volume.
    plan = build_migration_plan(
        str(source), str(target_parent),
        min_free_margin_bytes=min_free_margin_bytes,
        require_different_volume=True,
    )
    if plan.get("rejected"):
        raise RuntimeError("缓存目录存在无法安全复制的对象；本次拒绝生成迁移计划")
    return {
        "schema": PLAN_SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "application": str(profile.get("application", "")),
        "category": str(profile["category"]),
        "source": str(source),
        "target_parent": plan["target_parent"],
        "target_name": plan["target_name"],
        "file_count": plan["file_count"],
        "total_bytes": plan["total_bytes"],
        "target_free_bytes": plan["target_free_bytes"],
        "required_free_bytes": plan["required_free_bytes"],
        "capacity_ok": plan["capacity_ok"],
        "different_volume": plan["different_volume"],
        "manifest": plan["manifest"],
        "rejected": [],
        "staging_plan": plan,
        "copy_enabled": False,
        "junction_enabled": False,
        "source_delete_enabled": False,
        "application_health_required": True,
        "notice": (
            "只读预检。下一步可以选择执行跨盘暂存复制并校验；不会自动切换浏览器/应用路径，"
            "不会删除源缓存。缓存重建行为仍须应用级验证。"
        ),
    }
