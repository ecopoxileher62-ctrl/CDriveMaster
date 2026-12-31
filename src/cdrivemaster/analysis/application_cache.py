from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone


APP_RULES = {
    "Edge": {"processes": ("msedge.exe",), "labels": ("EdgeHTTP缓存", "Edge代码缓存", "EdgeGPU缓存")},
    "Chrome": {"processes": ("chrome.exe",), "labels": ("ChromeHTTP缓存", "Chrome代码缓存", "ChromeGPU缓存")},
    "Firefox": {"processes": ("firefox.exe",), "labels": ("Firefox缓存",)},
    "Adobe": {"processes": ("Photoshop.exe", "Illustrator.exe", "Premiere Pro.exe",
                            "AfterFX.exe", "Adobe Media Encoder.exe"),
              "labels": ("Adobe媒体缓存",)},
}
SCHEMA = "cdrivemaster.application-cache-report.v2"


def _running_processes() -> dict:
    """Read-only process-name probe. Does not terminate applications."""
    if os.name != "nt":
        return {"supported": False, "running": [], "error": "仅 Windows 支持进程探测"}
    exe = shutil.which("tasklist.exe") or "tasklist.exe"
    try:
        cp = subprocess.run(
            [exe, "/FO", "CSV", "/NH"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=20, shell=False, check=False,
        )
        if cp.returncode != 0:
            return {"supported": True, "running": [], "error": (cp.stderr or cp.stdout)[-2000:]}
        import csv
        from io import StringIO
        names = set()
        for row in csv.reader(StringIO(cp.stdout)):
            if row:
                names.add(row[0].strip().casefold())
        return {"supported": True, "running": sorted(names), "error": None}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"supported": True, "running": [], "error": repr(exc)}


def _candidate_inventory(cleanup_preview: dict, labels: tuple[str, ...]) -> tuple[list[dict], int]:
    """Build exact per-file cache evidence; duplicate paths are counted once."""
    allowed = set(labels)
    seen: set[str] = set()
    rows: list[dict] = []
    overlaps = 0
    for candidate in cleanup_preview.get("candidates", []) or []:
        category = str(candidate.get("category", ""))
        if category not in allowed:
            continue
        raw_path = str(candidate.get("path", "")).strip()
        if not raw_path:
            continue
        # Windows paths are case-insensitive. normcase also handles native paths on Windows.
        key = os.path.normcase(os.path.abspath(os.path.normpath(raw_path))).casefold()
        if key in seen:
            overlaps += 1
            continue
        seen.add(key)
        try:
            size = max(0, int(candidate.get("size_bytes", 0) or 0))
        except (TypeError, ValueError):
            size = 0
        rows.append({
            "path": raw_path,
            "category": category,
            "size_bytes": size,
            "mtime": candidate.get("mtime"),
            "rule_id": candidate.get("rule_id"),
        })
    return rows, overlaps


def build_application_cache_report(cleanup_preview: dict, process_probe=None) -> dict:
    """
    Build per-application cache evidence from the existing narrow candidate report.
    Prefer exact file candidates; use category aggregates only for older report schemas.
    Candidate bytes are logical sizes, never promised reclaimable bytes.
    """
    probe = (process_probe or _running_processes)()
    running = set(probe.get("running", []))
    rows = []
    total_overlaps = 0
    used_exact_inventory = bool(cleanup_preview.get("candidates"))
    truncated = cleanup_preview.get("candidate_list_truncated") is True
    precision = ("CATEGORY_TOTALS_PARTIAL_PATHS" if truncated else
                 "EXACT_FILE_PATHS" if used_exact_inventory else "CATEGORY_AGGREGATE_FALLBACK")
    for app, rule in APP_RULES.items():
        categories = []
        files = 0
        logical_bytes = 0
        exact_rows, overlaps = _candidate_inventory(cleanup_preview, rule["labels"])
        total_overlaps += overlaps
        if truncated:
            # The preview aggregates all discovered files even when details are capped.
            # Keep only known paths, never fabricate missing per-file evidence.
            for label in rule["labels"]:
                entries = [x for x in exact_rows if x["category"] == label]
                stats = cleanup_preview.get("categories", {}).get(label) or {}
                count = max(len(entries), int(stats.get("files", 0) or 0))
                size = max(sum(x["size_bytes"] for x in entries), int(stats.get("bytes", 0) or 0))
                if not count and not size:
                    continue
                categories.append({
                    "category": label, "files": count, "logical_bytes": size,
                    "candidate_paths": [x["path"] for x in entries[:500]],
                    "path_list_truncated": count > min(len(entries), 500),
                })
                files += count
                logical_bytes += size
        elif used_exact_inventory:
            by_label: dict[str, list[dict]] = {}
            for candidate in exact_rows:
                by_label.setdefault(candidate["category"], []).append(candidate)
            for label, entries in by_label.items():
                categories.append({
                    "category": label,
                    "files": len(entries),
                    "logical_bytes": sum(x["size_bytes"] for x in entries),
                    "candidate_paths": [x["path"] for x in entries[:500]],
                    "path_list_truncated": len(entries) > 500,
                })
                files += len(entries)
                logical_bytes += sum(x["size_bytes"] for x in entries)
        else:
            for label in rule["labels"]:
                stats = cleanup_preview.get("categories", {}).get(label)
                if not stats:
                    continue
                count = max(0, int(stats.get("files", 0) or 0))
                size = max(0, int(stats.get("bytes", 0) or 0))
                categories.append({
                    "category": label,
                    "files": count,
                    "logical_bytes": size,
                    "candidate_paths": [],
                    "path_list_truncated": False,
                })
                files += count
                logical_bytes += size

        processes = [x.casefold() for x in rule["processes"]]
        active = sorted(x for x in processes if x in running)
        if not probe.get("supported"):
            process_state = "UNSUPPORTED"
            can_consider_quarantine = False
        elif probe.get("error"):
            process_state = "UNKNOWN"
            can_consider_quarantine = False
        elif active:
            process_state = "RUNNING"
            can_consider_quarantine = False
        else:
            process_state = "NOT_DETECTED"
            can_consider_quarantine = logical_bytes > 0

        rows.append({
            "application": app,
            "categories": categories,
            "candidate_files": files,
            "candidate_logical_bytes": logical_bytes,
            "process_state": process_state,
            "active_processes": active,
            "can_consider_quarantine": can_consider_quarantine,
            "inventory_precision": precision,
            "duplicate_path_entries_skipped": overlaps,
            "risk": "中",
            "recommended_action": (
                "先正常退出该应用，重新扫描并确认候选文件仍属于可重建缓存；"
                "然后逐项审核隔离计划。"
            ),
            "warning": (
                "未检测到进程不等于没有文件句柄或后台服务；"
                "候选逻辑大小不等于实际释放量。隔离前仍需文件锁/句柄检查。"
            ),
        })

    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "process_probe": {
            "supported": bool(probe.get("supported")),
            "error": probe.get("error"),
        },
        "inventory_precision": precision,
        "duplicate_path_entries_skipped": total_overlaps,
        "applications": rows,
        "total_candidate_files": sum(x["candidate_files"] for x in rows),
        "total_candidate_logical_bytes": sum(x["candidate_logical_bytes"] for x in rows),
        "notice": (
            "优先使用逐文件候选清单并按规范化路径去重，避免重复条目放大缓存统计；"
            "明细达到上限时采用完整分类统计并标记路径不全；旧版报告缺少逐文件路径时回退到分类汇总。"
            "本报告不读取缓存内容、不终止进程、不移动或删除文件；"
            "进程未检测到不能替代 Windows 句柄检查。"
        ),
    }
