from __future__ import annotations

import os
from pathlib import Path


REPARSE_POINT = 0x0400


def _has_reparse_ancestor(path: Path) -> bool:
    """Reject a candidate if the leaf or any existing ancestor is a link/reparse point."""
    try:
        absolute = Path(os.path.abspath(os.path.normpath(str(path))))
        chain = list(reversed((absolute, *absolute.parents)))
        for item in chain:
            try:
                st = item.lstat()
            except FileNotFoundError:
                continue
            if item.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & REPARSE_POINT):
                return True
        return False
    except (OSError, RuntimeError, ValueError):
        return True


def _existing_dirs(paths: list[tuple[str, Path]], category: str, risk: str, notes: str) -> list[dict]:
    found = []
    seen = set()
    for label, path in paths:
        try:
            # Do not resolve first: resolve() follows a symlink and can hide that
            # the discovered cache path itself was redirected elsewhere.
            if _has_reparse_ancestor(path):
                continue
            if not path.is_dir():
                continue
            resolved = path.resolve(strict=True)
            key = os.path.normcase(str(resolved)).casefold()
            if key in seen:
                continue
            seen.add(key)
            found.append({
                "application": label,
                "category": category,
                "path": str(resolved),
                "risk": risk,
                "migration_candidate": category in {"regenerable_media_cache", "browser_rebuildable_cache", "developer_package_cache"},
                "notes": notes,
                "automatic_migration_enabled": False,
                "discovery_path_reparse_checked": True,
            })
        except (OSError, RuntimeError, ValueError):
            continue
    return found


def discover_migration_profiles(home: str | Path | None = None, env: dict | None = None) -> dict:
    """
    Discover known cache-only locations. This is inventory, not migration approval.
    Browser profiles, application databases, credentials and user content are excluded.
    """
    home_path = Path(home or Path.home())
    env = dict(os.environ if env is None else env)
    local = Path(env.get("LOCALAPPDATA", home_path / "AppData/Local"))
    roaming = Path(env.get("APPDATA", home_path / "AppData/Roaming"))
    candidates: list[dict] = []

    import re
    design = []
    for base in (roaming / "SketchUp", local / "SketchUp"):
        if not base.is_absolute() or _has_reparse_ancestor(base):
            continue
        try:
            for version in base.iterdir():
                if not re.fullmatch(r"SketchUp ?20[0-9]{2}", version.name, re.I) or _has_reparse_ancestor(version):
                    continue
                for web in version.iterdir():
                    if not re.fullmatch(r"WebCache(?:[-_][0-9.]+)?", web.name, re.I):
                        continue
                    for profile in (web, web / "Default"):
                        for leaf in ("Cache", "Code Cache", "GPUCache"):
                            design.append((f"{version.name} · {leaf}", profile / leaf))
        except OSError:
            continue
    candidates += _existing_dirs(design, "browser_rebuildable_cache", "MEDIUM",
                                 "仅网页缓存。关闭 SketchUp 后检查，不含模型和登录数据。")
    candidates += _existing_dirs([("Photoshop / Lightroom · Camera Raw", local / "Adobe/CameraRaw/Cache")],
                                 "regenerable_media_cache", "MEDIUM", "共享预览缓存，退出 Adobe 软件后处理。")
    # Adobe: only known media/cache directories, never whole Adobe or user profile.
    adobe_paths = [
        ("Adobe Media Cache Files", local / "Adobe/Common/Media Cache Files"),
        ("Adobe Media Cache", local / "Adobe/Common/Media Cache"),
    ]
    candidates += _existing_dirs(
        adobe_paths, "regenerable_media_cache", "MEDIUM",
        "仅限媒体缓存；迁移前必须关闭相关 Adobe 应用并验证项目可重新打开。"
    )

    # Browsers: only cache subfolders, never Cookies, Login Data, History or whole profile.
    browser_paths = []
    for browser, base in [
        ("Edge", local / "Microsoft/Edge/User Data"),
        ("Chrome", local / "Google/Chrome/User Data"),
    ]:
        try:
            if base.is_dir() and not _has_reparse_ancestor(base):
                for profile in [base / "Default", *sorted(base.glob("Profile *"))]:
                    browser_paths.extend([
                        (f"{browser} {profile.name} Cache", profile / "Cache"),
                        (f"{browser} {profile.name} Code Cache", profile / "Code Cache"),
                        (f"{browser} {profile.name} GPUCache", profile / "GPUCache"),
                    ])
        except OSError:
            pass
    candidates += _existing_dirs(
        browser_paths, "browser_rebuildable_cache", "MEDIUM",
        "仅限浏览器缓存子目录；不包含 Cookie、密码、历史记录、扩展数据或配置数据库。"
    )

    # Firefox cache2 lives under profile storage; no other profile data is selected.
    firefox_base = roaming / "Mozilla/Firefox/Profiles"
    firefox_paths = []
    try:
        if firefox_base.is_dir() and not _has_reparse_ancestor(firefox_base):
            for profile in sorted(firefox_base.iterdir()):
                firefox_paths.append((f"Firefox {profile.name} cache2", profile / "cache2"))
    except OSError:
        pass
    candidates += _existing_dirs(
        firefox_paths, "browser_rebuildable_cache", "MEDIUM",
        "仅限 cache2；不包含 Firefox 配置、Cookie、密码或书签。"
    )

    # Developer caches are user-configured and must be discovered from tool config
    # rather than assuming one universal path.
    dev_paths = []
    npm_cache = env.get("NPM_CONFIG_CACHE")
    pip_cache = env.get("PIP_CACHE_DIR")
    yarn_cache = env.get("YARN_CACHE_FOLDER")
    pnpm_store = env.get("PNPM_STORE_DIR")
    if npm_cache:
        dev_paths.append(("npm cache", Path(npm_cache)))
    if pip_cache:
        dev_paths.append(("pip cache", Path(pip_cache)))
    if yarn_cache:
        dev_paths.append(("Yarn cache", Path(yarn_cache)))
    if pnpm_store:
        dev_paths.append(("pnpm store", Path(pnpm_store)))
    candidates += _existing_dirs(
        dev_paths, "developer_package_cache", "MEDIUM",
        "只接受工具配置明确给出的缓存/Store 路径；迁移前需关闭包管理器与构建任务。"
    )

    candidates = list({os.path.normcase(c["path"]): c for c in candidates}.values())
    candidates.sort(key=lambda x: (x["risk"], x["application"].casefold(), x["path"].casefold()))
    return {
        "schema": "cdrivemaster.migration-profiles.v2",
        "read_only": True,
        "execution_performed": False,
        "automatic_migration_enabled": False,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "protected_categories": [
            "浏览器 Cookies/密码/历史记录/配置数据库",
            "Adobe 项目文件、插件、预设和授权数据",
            "微信/QQ 聊天资料与数据库",
            "Docker volumes、容器可写层和镜像层",
            "Windows、Program Files、ProgramData、用户配置根目录",
        ],
        "notice": (
            "发现路径不等于允许迁移；须逐个应用关闭、占用检查、目标容量预检和应用级健康验证。"
            "候选路径及其现存祖先若为符号链接或 Windows 重解析点，将被排除。"
        ),
    }

def design_inventory(report, roots=None):
    rows = [r for r in report["candidates"] if r["application"].lower().startswith(
        ("sketchup", "photoshop", "adobe media cache"))]
    if roots is None:
        roots = [Path("C:/"), Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Temp"]
        if os.environ.get("TEMP"):
            roots.append(Path(os.environ["TEMP"]))
    scratch, incomplete = {}, False
    for root in set(roots):
        if not root.is_absolute() or _has_reparse_ancestor(root):
            incomplete = True
            continue
        try:
            for path in root.iterdir():
                if path.name.casefold().startswith("photoshop temp") and not _has_reparse_ancestor(path) and path.is_file():
                    scratch[path] = path.stat().st_size
        except OSError:
            incomplete = True
    return dict(report, candidates=rows, candidate_count=len(rows),
                scratch_bytes=sum(scratch.values()), scratch_count=len(scratch), incomplete=incomplete)
