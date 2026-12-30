from __future__ import annotations

import os
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Iterable

from ..platform_stat import entry_stat
from ..windows_paths import scandir_entries

REPARSE = 0x0400
MAX_ITEMS = 200_000

@dataclass
class DirectoryFinding:
    path: str
    category: str
    bytes: int
    files: int
    directories: int
    last_modified: float | None
    risk: str
    recommendation: str

@dataclass
class AnalysisIssue:
    path: str
    error: str


def _is_reparse(st: os.stat_result, path: Path) -> bool:
    return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def _known_roots() -> list[tuple[Path, str, str, str]]:
    """
    Discover likely high-footprint locations without reading file contents.
    Tuple: path, category, risk, recommendation.
    """
    roots: list[tuple[Path, str, str, str]] = []
    local = os.environ.get("LOCALAPPDATA")
    roaming = os.environ.get("APPDATA")
    userprofile = os.environ.get("USERPROFILE")

    if local:
        p = Path(local)
        roots.append((p, "AppData Local 总览", "高（混合用户数据）", "先按子目录分析；不得整体清理或搬迁"))
        for rel, label, risk, rec in [
            ("Temp", "用户临时文件", "中", "按文件类型和占用状态筛选，不能仅凭目录名删除"),
            ("Packages", "Microsoft Store 应用数据", "高", "仅调用应用/系统支持的管理方式"),
            ("Docker", "Docker 用户数据", "高", "通过 Docker 自身命令管理，不直接删除"),
            ("Programs", "用户级软件安装", "高", "使用软件自身卸载/迁移机制"),
            ("npm-cache", "npm 缓存", "低（需工具复核）", "优先使用 npm cache verify/clean"),
            ("pip/Cache", "Python pip 缓存", "低（需工具复核）", "优先使用 pip cache info/purge"),
            ("pnpm/store", "pnpm 内容寻址存储", "中", "优先使用 pnpm store prune"),
            ("Yarn/Cache", "Yarn 缓存", "低（需工具复核）", "优先使用 Yarn 自身缓存命令"),
            ("Adobe/Common/Media Cache Files", "Adobe 媒体缓存", "中", "关闭 Adobe 应用后由专用规则复核"),
        ]:
            roots.append((p / rel, label, risk, rec))

        for app in ("Tencent", "Tencent/WeChat", "Tencent/QQ", "微信", "WeChat", "QQ"):
            q = p / app
            roots.append((q, "微信/QQ及腾讯应用数据", "高（可能含聊天资料）", "只分析占用；不得自动清理或迁移"))

    if roaming:
        p = Path(roaming)
        roots.append((p, "AppData Roaming 总览", "高（应用配置与用户数据）", "只分析占用；不得整体清理或搬迁"))
        for rel, label in [
            ("Tencent", "腾讯应用数据"),
            ("Microsoft/Teams", "Teams 用户数据"),
            ("Code", "VS Code 用户数据"),
            ("npm", "npm 用户配置"),
        ]:
            roots.append((p / rel, label, "高", "先识别具体子目录和数据用途"))

    if userprofile:
        p = Path(userprofile)
        for rel, label in [
            ("Downloads", "下载目录"),
            ("Desktop", "桌面文件"),
            ("Documents", "文档"),
            ("Videos", "视频"),
        ]:
            roots.append((p / rel, label, "高（个人文件）", "仅提供占用分析；默认保护，不自动删除"))

    # Keep only existing paths, de-duplicate nested roots later during traversal.
    unique = {}
    for row in roots:
        key = str(row[0]).casefold()
        unique[key] = row
    return list(unique.values())


def analyze_directories(
    roots: Iterable[tuple[Path, str, str, str]] | None = None,
    max_items: int = MAX_ITEMS,
) -> dict:
    """
    Read-only directory size inventory. Does not read file contents or mutate files.
    When roots overlap, files are counted once by file identity where available.
    """
    roots = list(_known_roots() if roots is None else roots)
    issues: list[AnalysisIssue] = []
    findings: list[DirectoryFinding] = []
    scanned_entries = 0
    truncated = False

    for root, category, risk, recommendation in roots:
        if not root.exists() or not root.is_dir():
            continue
        # Each root is measured independently. Roots may overlap, so their
        # totals are useful for drill-down but must not be added together.
        seen_files: set[tuple[int, int]] = set()
        total_bytes = 0
        file_count = 0
        dir_count = 0
        newest: float | None = None
        stack = [root]

        while stack:
            current = stack.pop()
            try:
                batch = scandir_entries(current, scanner=os.scandir)
            except OSError as exc:
                issues.append(AnalysisIssue(str(current), repr(exc)))
                continue

            for entry in batch:
                scanned_entries += 1
                if scanned_entries > max_items:
                    truncated = True
                    stack.clear()
                    break
                path = Path(entry.path)
                try:
                    st = entry_stat(entry, follow_symlinks=False)
                except OSError as exc:
                    issues.append(AnalysisIssue(str(path), repr(exc)))
                    continue

                if _is_reparse(st, path):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    dir_count += 1
                    stack.append(path)
                elif entry.is_file(follow_symlinks=False):
                    ident = (int(getattr(st, "st_dev", 0)), int(getattr(st, "st_ino", 0)))
                    if ident != (0, 0) and ident in seen_files:
                        continue
                    if ident != (0, 0):
                        seen_files.add(ident)
                    total_bytes += int(st.st_size)
                    file_count += 1
                    newest = max(newest or 0, float(st.st_mtime))

        findings.append(DirectoryFinding(
            path=str(root),
            category=category,
            bytes=total_bytes,
            files=file_count,
            directories=dir_count,
            last_modified=newest,
            risk=risk,
            recommendation=recommendation,
        ))
        if truncated:
            break

    findings.sort(key=lambda x: x.bytes, reverse=True)
    return {
        "stage": "G1.2-read-only-directory-inventory",
        "read_only": True,
        "files_opened_or_read": 0,
        "scanned_entries": scanned_entries,
        "truncated": truncated,
        "findings": [asdict(x) for x in findings],
        "issues": [asdict(x) for x in issues[:500]],
        "totals_are_non_additive": True,
        "safety_notice": (
            "本报告只统计文件元数据和大小，不读取文件内容。各根目录独立统计，"
            "根目录可能互相嵌套，因此各行不能直接相加。AppData、微信/QQ、"
            "浏览器配置、桌面/文档/下载均可能包含重要资料；占用大不等于可清理。"
        ),
    }
