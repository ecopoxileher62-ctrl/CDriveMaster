from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "cdrivemaster.software-residue-report.v1"
DEFAULT_MIN_BYTES = 500 * 1024 * 1024
DEFAULT_MIN_AGE_DAYS = 90
MAX_ROOT_ENTRIES = 20_000
MAX_MEASURE_ENTRIES = 100_000


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _registry_inventory() -> tuple[list[dict], list[dict]]:
    """Read Windows uninstall registry metadata only; never invokes uninstall commands."""
    if os.name != "nt":
        return [], [{"source": "registry", "status": "UNSUPPORTED_PLATFORM"}]
    try:
        import winreg
    except ImportError:
        return [], [{"source": "registry", "status": "UNAVAILABLE"}]

    locations = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", getattr(winreg, "KEY_WOW64_64KEY", 0)),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", getattr(winreg, "KEY_WOW64_32KEY", 0)),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0),
    ]
    apps, issues, seen = [], [], set()
    for hive, key_path, view in locations:
        try:
            with winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ | view) as root:
                count = winreg.QueryInfoKey(root)[0]
                for index in range(min(count, MAX_ROOT_ENTRIES)):
                    try:
                        sub_name = winreg.EnumKey(root, index)
                        with winreg.OpenKey(root, sub_name, 0, winreg.KEY_READ) as sub:
                            values = {}
                            for name in ("DisplayName", "Publisher", "InstallLocation", "DisplayIcon", "UninstallString", "InstallDate"):
                                try:
                                    values[name] = winreg.QueryValueEx(sub, name)[0]
                                except OSError:
                                    pass
                        display_name = str(values.get("DisplayName") or "").strip()
                        if not display_name:
                            continue
                        install = str(values.get("InstallLocation") or "").strip().strip('"')
                        icon = str(values.get("DisplayIcon") or "").strip().strip('"')
                        if not install and icon:
                            icon_path = icon.split(",")[0].strip().strip('"')
                            if Path(icon_path).suffix.casefold() in {".exe", ".dll"}:
                                install = str(Path(icon_path).parent)
                        identity = (display_name.casefold(), install.casefold())
                        if identity in seen:
                            continue
                        seen.add(identity)
                        apps.append({
                            "display_name": display_name,
                            "publisher": str(values.get("Publisher") or ""),
                            "install_location": install,
                            "install_location_exists": bool(install and Path(install).exists()),
                            "install_date": str(values.get("InstallDate") or ""),
                            "uninstall_command_present": bool(values.get("UninstallString")),
                        })
                    except OSError as exc:
                        issues.append({"source": key_path, "index": index, "error": repr(exc)})
                if count > MAX_ROOT_ENTRIES:
                    issues.append({"source": key_path, "status": "TRUNCATED", "entry_count": count})
        except FileNotFoundError:
            continue
        except OSError as exc:
            issues.append({"source": key_path, "error": repr(exc)})
    return apps, issues


def _measure_folder(root: Path, max_entries: int = MAX_MEASURE_ENTRIES) -> dict:
    total = files = dirs = errors = scanned = 0
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    scanned += 1
                    if scanned > max_entries:
                        return {"bytes": total, "files": files, "directories": dirs,
                                "errors": errors + 1, "truncated": True}
                    try:
                        p = Path(entry.path)
                        st = entry.stat(follow_symlinks=False)
                        if entry.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400):
                            errors += 1
                        elif entry.is_dir(follow_symlinks=False):
                            dirs += 1
                            stack.append(p)
                        elif entry.is_file(follow_symlinks=False):
                            files += 1
                            total += int(st.st_size)
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
    return {"bytes": total, "files": files, "directories": dirs,
            "errors": errors, "truncated": False}


def _candidate_roots(env: dict | None = None, home: str | Path | None = None) -> list[tuple[str, Path]]:
    env = dict(os.environ if env is None else env)
    home = Path(home or Path.home())
    roots = []
    for label, raw in [
        ("Program Files", env.get("ProgramFiles")),
        ("Program Files (x86)", env.get("ProgramFiles(x86)")),
        ("ProgramData", env.get("ProgramData")),
        ("用户 Local Programs", str(home / "AppData" / "Local" / "Programs")),
    ]:
        if not raw:
            continue
        try:
            p = Path(raw).resolve(strict=True)
            if p.is_dir() and not _is_reparse(p):
                roots.append((label, p))
        except (OSError, RuntimeError):
            continue
    return roots


def build_software_residue_report(
    *,
    registry_apps: list[dict] | None = None,
    roots: list[tuple[str, str | Path]] | None = None,
    min_bytes: int = DEFAULT_MIN_BYTES,
    min_age_days: int = DEFAULT_MIN_AGE_DAYS,
    now: float | None = None,
) -> dict:
    """Read-only orphan-folder triage; every folder remains manual-review-only."""
    if min_bytes < 1 or min_age_days < 1 or min_age_days > 3650:
        raise ValueError("扫描阈值无效")
    issues = []
    if registry_apps is None:
        apps, registry_issues = _registry_inventory()
        issues.extend(registry_issues)
    else:
        apps = list(registry_apps)

    if roots is None:
        root_rows = _candidate_roots()
    else:
        # Preserve the caller-supplied path until reparse-point checks run; resolving
        # first would erase evidence that the selected root itself was a symlink.
        root_rows = [(label, Path(path).absolute()) for label, path in roots]

    known_locations = []
    for app in apps:
        raw = str(app.get("install_location") or "").strip()
        if raw:
            try:
                known_locations.append(Path(raw).resolve(strict=False))
            except (OSError, RuntimeError):
                pass

    current = datetime.now(timezone.utc).timestamp() if now is None else now
    cutoff = current - min_age_days * 86400
    candidates = []
    scanned_roots = []

    for label, root in root_rows:
        if not root.is_dir() or _is_reparse(root):
            issues.append({"path": str(root), "error": "根目录无效或为重解析点"})
            continue
        scanned_roots.append({"label": label, "path": str(root)})
        try:
            with os.scandir(root) as entries:
                for index, entry in enumerate(entries):
                    if index >= MAX_ROOT_ENTRIES:
                        issues.append({"path": str(root), "status": "TRUNCATED"})
                        break
                    try:
                        p = Path(entry.path).resolve(strict=True)
                        st = p.stat(follow_symlinks=False)
                        if not entry.is_dir(follow_symlinks=False) or _is_reparse(p):
                            continue
                        # Do not descend into known installed application locations.
                        if any(loc == p or loc.is_relative_to(p) or p.is_relative_to(loc) for loc in known_locations):
                            continue
                        measured = _measure_folder(p)
                        try:
                            age_days = max(0, int((current - st.st_mtime) / 86400))
                        except (OSError, OverflowError):
                            age_days = None
                        if measured["bytes"] < min_bytes or age_days is None or age_days < min_age_days:
                            continue
                        candidates.append({
                            "name": p.name, "path": str(p), "root_label": label,
                            "logical_bytes": measured["bytes"], "file_count": measured["files"],
                            "directory_count": measured["directories"], "age_days_since_directory_change": age_days,
                            "errors": measured["errors"], "truncated": measured["truncated"],
                            "risk": "高（用途未确认）",
                            "classification": "UNREGISTERED_FOLDER_CANDIDATE",
                            "action": "人工核实软件是否已卸载、是否为便携软件/游戏库/插件/共享组件；不得自动删除或迁移。",
                            "execution_enabled": False,
                        })
                    except OSError as exc:
                        issues.append({"path": entry.path, "error": repr(exc)})
        except OSError as exc:
            issues.append({"path": str(root), "error": repr(exc)})

    candidates.sort(key=lambda row: row["logical_bytes"], reverse=True)
    missing_entries = [
        {
            "display_name": app.get("display_name", ""),
            "publisher": app.get("publisher", ""),
            "install_location": app.get("install_location", ""),
            "status": "INSTALL_LOCATION_MISSING",
            "action": "仅提示卸载注册信息可能过期；不代表磁盘残留，也不自动删除注册表项。",
        }
        for app in apps
        if app.get("install_location") and not Path(str(app["install_location"])).exists()
    ]
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "cleanup_enabled": False,
        "registry_app_count": len(apps),
        "candidate_folder_count": len(candidates),
        "candidate_logical_bytes": sum(x["logical_bytes"] for x in candidates),
        "candidate_roots": scanned_roots,
        "minimum_folder_size_bytes": min_bytes,
        "minimum_folder_age_days": min_age_days,
        "unregistered_folder_candidates": candidates,
        "stale_uninstall_entries": missing_entries,
        "issues": issues[:1000],
        "notice": (
            "未被卸载注册表映射的目录不等于垃圾文件：可能是便携软件、游戏库、插件、共享组件或用户数据。"
            "目录修改时间也不代表最后使用时间。报告只提供人工复核线索，不授权删除、移动、压缩或修改注册表。"
        ),
    }
