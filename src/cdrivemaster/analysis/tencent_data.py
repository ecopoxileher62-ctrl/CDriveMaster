from __future__ import annotations

import os
from pathlib import Path
from datetime import datetime, timezone

SCHEMA = "cdrivemaster.tencent-data-inventory.v1"
DEFAULT_MAX_ENTRIES = 200_000

# These are discovery roots only. They are never treated as cleanup permissions.
def discover_tencent_data_roots(env: dict | None = None) -> list[dict]:
    env = os.environ if env is None else env
    user = Path(env.get("USERPROFILE") or Path.home())
    local = Path(env.get("LOCALAPPDATA") or user / "AppData/Local")
    roaming = Path(env.get("APPDATA") or user / "AppData/Roaming")
    documents = Path(env.get("USERPROFILE") or Path.home()) / "Documents"

    candidates = [
        ("微信", documents / "WeChat Files", "微信桌面版常见数据目录"),
        ("QQ", documents / "Tencent Files", "QQ 桌面版常见数据目录"),
        ("微信", local / "Tencent" / "WeChat", "微信应用本地数据候选"),
        ("微信", roaming / "Tencent" / "WeChat", "微信漫游配置候选"),
        ("QQ", local / "Tencent" / "QQ", "QQ 应用本地数据候选"),
        ("QQ", roaming / "Tencent" / "QQ", "QQ 漫游配置候选"),
    ]
    seen: set[str] = set()
    roots = []
    for app, path, note in candidates:
        key = os.path.normcase(os.path.abspath(os.path.normpath(str(path)))).casefold()
        if key in seen or not path.exists() or not path.is_dir() or _is_reparse(path):
            continue
        seen.add(key)
        roots.append({"application": app, "path": str(path), "note": note})
    return roots


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
        return path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400)
    except OSError:
        return True


def _classify(relative_parts: tuple[str, ...], filename: str) -> tuple[str, str]:
    parts = tuple(p.casefold() for p in relative_parts)
    name = filename.casefold()
    joined = "/".join(parts)
    # Directory semantics take precedence over extensions.
    if any(x in parts for x in ("msg", "message", "messages", "db_storage", "database", "contact", "contacts")) or name.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm")):
        return "聊天记录与数据库", "高（重要个人数据）"
    if any(x in joined for x in ("video", "videos", "videocache")) or name.endswith((".mp4", ".mov", ".mkv", ".avi", ".wmv")):
        return "视频与视频缓存", "高（可能为用户内容）"
    if any(x in joined for x in ("image", "images", "picture", "pictures", "thumb", "thumbnail")) or name.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp")):
        return "图片与缩略图", "高（可能为用户内容）"
    if any(x in joined for x in ("file", "files", "filecache", "msgattach", "attachment", "attachments")) or name.endswith((".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".7z", ".rar")):
        return "文件与聊天附件", "高（可能为用户文件）"
    if any(x in joined for x in ("cache", "temp", "tmp", "log", "logs")):
        return "缓存与临时数据", "中（需确认可重建性）"
    return "其他/未知数据", "高（用途未确认）"


def _account_roots(discovery_roots: list[dict]) -> list[dict]:
    accounts = []
    for root in discovery_roots:
        path = Path(root["path"])
        try:
            children = sorted(path.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            children = []
        # WeChat Files / Tencent Files usually contain account folders.
        account_dirs = [p for p in children if p.is_dir() and not _is_reparse(p)]
        if account_dirs:
            for account in account_dirs:
                accounts.append({
                    "application": root["application"],
                    "account_label": account.name,
                    "path": str(account),
                    "discovery_root": root["path"],
                    "note": root["note"],
                })
        else:
            accounts.append({
                "application": root["application"],
                "account_label": "应用数据目录",
                "path": root["path"],
                "discovery_root": root["path"],
                "note": root["note"],
            })
    return accounts


def build_tencent_data_inventory(
    discovery_roots: list[dict] | None = None,
    *,
    max_entries: int = DEFAULT_MAX_ENTRIES,
) -> dict:
    """Bounded, read-only metadata inventory for WeChat/QQ; never reads file contents."""
    if max_entries <= 0:
        raise ValueError("max_entries 必须大于 0")
    roots = discover_tencent_data_roots() if discovery_roots is None else list(discovery_roots)
    accounts = _account_roots(roots)
    findings: list[dict] = []
    issues: list[dict] = []
    scanned = 0
    truncated = False
    seen_accounts: set[str] = set()

    for account in accounts:
        account_path = Path(account["path"])
        key = os.path.normcase(os.path.abspath(os.path.normpath(str(account_path)))).casefold()
        if key in seen_accounts:
            continue
        seen_accounts.add(key)
        if not account_path.exists() or not account_path.is_dir() or _is_reparse(account_path):
            continue

        buckets: dict[str, dict] = {}
        stack: list[tuple[Path, tuple[str, ...]]] = [(account_path, ())]
        while stack:
            current, rel_parts = stack.pop()
            try:
                with os.scandir(current) as entries:
                    batch = list(entries)
            except OSError as exc:
                issues.append({"path": str(current), "error": repr(exc)})
                continue

            for entry in batch:
                scanned += 1
                if scanned > max_entries:
                    truncated = True
                    stack.clear()
                    break
                path = Path(entry.path)
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    issues.append({"path": str(path), "error": repr(exc)})
                    continue
                if path.is_symlink() or bool(int(getattr(st, "st_file_attributes", 0)) & 0x400):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append((path, rel_parts + (entry.name,)))
                elif entry.is_file(follow_symlinks=False):
                    category, risk = _classify(rel_parts, entry.name)
                    row = buckets.setdefault(category, {
                        "application": account["application"],
                        "account_label": account["account_label"],
                        "category": category,
                        "risk": risk,
                        "path": str(account_path),
                        "files": 0,
                        "logical_bytes": 0,
                        "latest_mtime": None,
                    })
                    row["files"] += 1
                    row["logical_bytes"] += max(0, int(st.st_size))
                    row["latest_mtime"] = max(row["latest_mtime"] or 0, float(st.st_mtime))
            if truncated:
                break

        findings.extend(buckets.values())
        if truncated:
            break

    findings.sort(key=lambda x: x["logical_bytes"], reverse=True)
    totals = {
        "account_count": len({(x["application"], x["account_label"], x["path"]) for x in accounts}),
        "category_count": len(findings),
        "file_count": sum(x["files"] for x in findings),
        "logical_bytes": sum(x["logical_bytes"] for x in findings),
    }
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "files_opened_or_read": 0,
        "execution_performed": False,
        "cleanup_authorized": False,
        "scanned_entries": scanned,
        "max_entries": max_entries,
        "truncated": truncated,
        "discovery_roots": roots,
        "findings": findings,
        "totals": totals,
        "issues": issues[:500],
        "notice": (
            "本报告只读取目录和文件元数据，不读取聊天内容、图片、视频或附件内容。"
            "分类依据目录名称及文件扩展名，只用于空间定位，不代表缓存可删除。"
            "聊天数据库、图片、视频和附件默认按个人资料保护；任何清理或迁移必须另行预检、备份、校验并由用户确认。"
        ),
    }
