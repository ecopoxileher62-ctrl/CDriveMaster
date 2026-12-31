from __future__ import annotations

import heapq
import os
import time
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Iterable

from ..platform_stat import entry_stat

REPARSE = 0x0400
MAX_REPORTED_CANDIDATES = 100_000

@dataclass
class Candidate:
    path: str
    size_bytes: int
    modified_time: float
    rule_id: str
    category: str
    risk: str
    reason: str

@dataclass
class ScanIssue:
    path: str
    error: str


def _is_reparse(st: os.stat_result, path: Path) -> bool:
    return path.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def _add_cache_root(roots, path: Path, rule: str, label: str, age: int = 7):
    roots.append((path, rule, label, "中（必须先关闭相关应用）", age))


def _safe_roots() -> list[tuple[Path, str, str, str, int]]:
    """
    Conservative cache discovery. Roots are narrowly scoped cache folders.
    These rules never authorize deletion.
    """
    roots: list[tuple[Path, str, str, str, int]] = []
    temp = os.environ.get("TEMP") or os.environ.get("TMP")
    if temp:
        roots.append((Path(temp), "TEMP-USER-001", "用户临时文件", "低（仍需逐项复核）", 7))

    windir = os.environ.get("WINDIR", r"C:\Windows")
    roots.append((Path(windir) / "Temp", "TEMP-WINDOWS-001", "Windows临时文件", "中（需管理员权限及复核）", 14))

    local = os.environ.get("LOCALAPPDATA")
    if local:
        base = Path(local)

        # Chromium: inspect only cache subfolders in Default/Profile N profiles.
        chromium_profiles = [
            base / "Microsoft/Edge/User Data",
            base / "Google/Chrome/User Data",
        ]
        for profile_root in chromium_profiles:
            if not profile_root.is_dir():
                continue
            try:
                profiles = [
                    p for p in profile_root.iterdir()
                    if p.is_dir() and (p.name == "Default" or p.name.startswith("Profile "))
                ]
            except OSError:
                profiles = []
            browser = "Edge" if "Edge" in str(profile_root) else "Chrome"
            for profile in profiles:
                for rel, suffix in (
                    (Path("Cache"), "HTTP"),
                    (Path("Code Cache"), "代码"),
                    (Path("GPUCache"), "GPU"),
                ):
                    _add_cache_root(
                        roots, profile / rel, "BROWSER-CACHE-002",
                        f"{browser}{suffix}缓存"
                    )

        # Firefox cache2 only; never scan profile databases or places.sqlite.
        firefox_profiles = base / "Mozilla/Firefox/Profiles"
        if firefox_profiles.is_dir():
            try:
                profiles = [p for p in firefox_profiles.iterdir() if p.is_dir()]
            except OSError:
                profiles = []
            for profile in profiles:
                _add_cache_root(roots, profile / "cache2", "FIREFOX-CACHE-001", "Firefox缓存")

        # Adobe shared media cache. Narrow directory; never scan preferences/projects.
        adobe_media = base / "Adobe/Common/Media Cache Files"
        _add_cache_root(roots, adobe_media, "ADOBE-MEDIA-CACHE-001", "Adobe媒体缓存", 14)

    # Deduplicate identical roots while preserving deterministic rule order.
    unique = {}
    for row in roots:
        unique[str(row[0]).casefold()] = row
    return list(unique.values())


def preview_cleanup_candidates(
    roots: Iterable[tuple[Path, str, str, str, int]] | None = None,
    now: float | None = None,
) -> dict:
    """Strictly read-only candidate discovery; never unlinks, renames or moves."""
    now = time.time() if now is None else now
    roots = list(_safe_roots() if roots is None else roots)
    candidate_heap: list[tuple[int, int, Candidate]] = []
    opportunity_groups: list[dict] = []
    issues: list[ScanIssue] = []
    skipped_reparse = 0
    seen: set[tuple[int, int]] = set()
    total_candidate_bytes = 0
    total_candidate_count = 0
    by_category: dict[str, dict[str, int]] = {}
    by_rule: dict[str, dict[str, int]] = {}

    for root, rule_id, category, risk, age_days in roots:
        try:
            if not root.exists() or not root.is_dir():
                continue
        except OSError as exc:
            issues.append(ScanIssue(str(root), repr(exc)))
            continue

        group = {"path": str(root), "rule_id": rule_id, "category": category,
                 "risk": risk, "files": 0, "bytes": 0}
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as entries:
                    batch = list(entries)
            except OSError as exc:
                issues.append(ScanIssue(str(current), repr(exc)))
                continue

            for entry in batch:
                path = Path(entry.path)
                try:
                    st = entry_stat(entry, follow_symlinks=False)
                except OSError as exc:
                    issues.append(ScanIssue(str(path), repr(exc)))
                    continue

                if _is_reparse(st, path):
                    skipped_reparse += 1
                    continue

                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue

                # Age is based on last modification time, not last access time.
                age = now - st.st_mtime
                if age < age_days * 86400:
                    continue

                identity = (int(getattr(st, "st_dev", 0)), int(getattr(st, "st_ino", 0)))
                if identity != (0, 0) and identity in seen:
                    continue
                if identity != (0, 0):
                    seen.add(identity)

                size = int(st.st_size)
                total_candidate_bytes += size
                total_candidate_count += 1
                cat = by_category.setdefault(category, {"files": 0, "bytes": 0})
                cat["files"] += 1
                cat["bytes"] += size
                rule = by_rule.setdefault(rule_id, {"files": 0, "bytes": 0})
                rule["files"] += 1
                rule["bytes"] += size

                group["files"] += 1
                group["bytes"] += size
                # Retain the largest files across the entire scan, not merely
                # the first files encountered before the reporting cap.
                if MAX_REPORTED_CANDIDATES > 0 and (
                    len(candidate_heap) < MAX_REPORTED_CANDIDATES or size > candidate_heap[0][0]
                ):
                    candidate = Candidate(
                        path=str(path),
                        size_bytes=size,
                        modified_time=float(st.st_mtime),
                        rule_id=rule_id,
                        category=category,
                        risk=risk,
                        reason=f"文件超过 {age_days} 天未修改；仅列为候选，不代表一定可删除",
                    )
                    item = (size, -total_candidate_count, candidate)
                    if len(candidate_heap) < MAX_REPORTED_CANDIDATES:
                        heapq.heappush(candidate_heap, item)
                    else:
                        heapq.heapreplace(candidate_heap, item)
        if group["files"]:
            opportunity_groups.append(group)

    candidates = [item[2] for item in sorted(candidate_heap, reverse=True)]
    return {
        "stage": "G1-cleanup-preview-read-only",
        "read_only": True,
        "deletion_performed": False,
        "candidate_count": total_candidate_count,
        "reported_candidate_count": len(candidates),
        "candidate_bytes": total_candidate_bytes,
        "candidate_list_truncated": total_candidate_count > len(candidates),
        "categories": by_category,
        "opportunity_groups": opportunity_groups,
        "rules": by_rule,
        "candidates": [asdict(c) for c in candidates],
        "issues": [asdict(i) for i in issues[:500]],
        "skipped_reparse_points": skipped_reparse,
        "safety_notice": (
            "这是候选清单，不是删除许可。文件年龄按最后修改时间计算，不等于长期未使用。"
            "执行清理前必须关闭相关应用、重新验证文件用途并由用户逐项确认。"
        ),
    }
