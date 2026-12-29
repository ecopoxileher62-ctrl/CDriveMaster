from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

def _run_readonly(label: str, argv: list[str], timeout: int = 12) -> dict:
    exe = shutil.which(argv[0])
    if not exe:
        return {"name": label, "available": False, "status": "未安装或不在 PATH", "command": argv}
    try:
        cp = subprocess.run(
            [exe, *argv[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
        return {
            "name": label,
            "available": True,
            "exit_code": cp.returncode,
            "stdout": cp.stdout[:8000],
            "stderr": cp.stderr[:2000],
            "command": [exe, *argv[1:]],
            "read_only": True,
        }
    except subprocess.TimeoutExpired:
        return {"name": label, "available": True, "status": "查询超时", "read_only": True}
    except OSError as exc:
        return {"name": label, "available": True, "status": f"执行失败：{exc!r}", "read_only": True}


def probe_developer_tools() -> dict:
    """
    Query installed tool locations/usage using informational commands only.
    No prune, clean, delete, stop, or mutation commands are invoked.
    """
    probes = [
        ("Python pip 缓存信息", ["pip", "cache", "info"]),
        ("npm 缓存位置", ["npm", "config", "get", "cache"]),
        ("pnpm store 位置", ["pnpm", "store", "path"]),
        ("Yarn 缓存位置", ["yarn", "cache", "dir"]),
        ("Docker 磁盘占用", ["docker", "system", "df"]),
    ]
    results = [_run_readonly(label, argv) for label, argv in probes]
    return {
        "stage": "G1.3-developer-tool-diagnostics",
        "read_only": True,
        "probes": results,
        "notice": (
            "仅查询工具位置或磁盘占用。没有执行 pip cache purge、npm cache clean、"
            "pnpm store prune、docker system prune 等清理命令。Docker 查询需要守护进程可用。"
        ),
    }


def discover_tencent_profiles() -> dict:
    """
    Locate common Tencent/WeChat/QQ data roots without reading their contents.
    Returns path existence and top-level metadata only; does not recurse.
    """
    candidates: list[tuple[str, Path, str]] = []
    env = os.environ
    roots = []
    for key in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "PUBLIC"):
        if env.get(key):
            roots.append(Path(env[key]))

    for base in roots:
        candidates.extend([
            ("微信/WeChat Files", base / "Documents" / "WeChat Files", "聊天资料保护"),
            ("微信/xwechat_files", base / "Documents" / "xwechat_files", "聊天资料保护"),
            ("微信/Tencent/WeChat", base / "Tencent" / "WeChat", "应用数据保护"),
            ("QQ/Tencent Files", base / "Documents" / "Tencent Files", "聊天资料保护"),
            ("QQ/Tencent/QQ", base / "Tencent" / "QQ", "应用数据保护"),
            ("腾讯通用数据", base / "Tencent", "混合数据，禁止自动清理"),
        ])

    seen: set[str] = set()
    findings = []
    for label, path, protection in candidates:
        key = str(path).casefold()
        if key in seen:
            continue
        seen.add(key)
        try:
            exists = path.is_dir()
        except OSError:
            exists = False
        if not exists:
            continue
        try:
            children = sum(1 for _ in os.scandir(path))
        except OSError:
            children = None
        findings.append({
            "name": label,
            "path": str(path),
            "exists": True,
            "top_level_entry_count": children,
            "protection": protection,
            "action": "仅待空间分析；默认禁止删除和自动迁移",
        })

    return {
        "stage": "G1.3-tencent-profile-discovery",
        "read_only": True,
        "profiles": findings,
        "notice": (
            "微信/QQ目录可能同时包含聊天数据库、原始图片视频、文件和缓存。"
            "目录存在不代表内容可清理；必须按版本、账号目录和文件用途进一步识别。"
        ),
    }
