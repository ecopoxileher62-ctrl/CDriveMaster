from __future__ import annotations

import os
import json
import time
import ctypes
import platform
import heapq
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, asdict
from typing import Any, Callable

from .platform_stat import entry_stat
from .windows_paths import scandir_entries

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

# Avoid traversing volatile/protected system locations where a normal directory walk
# is either misleading or likely to produce noise. These are skipped, not modified.
DEFAULT_SKIP_NAMES = {
    "$RECYCLE.BIN",
    "System Volume Information",
    "$WinREAgent",
}


def _is_reparse_point(path: Path, st: os.stat_result | None = None) -> bool:
    try:
        st = st or path.lstat()
        attrs = getattr(st, "st_file_attributes", 0)
        return path.is_symlink() or bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False


def _disk_usage_windows(root: Path) -> dict[str, int] | None:
    if os.name != "nt":
        return None
    free_available = ctypes.c_ulonglong()
    total = ctypes.c_ulonglong()
    total_free = ctypes.c_ulonglong()
    fn = ctypes.windll.kernel32.GetDiskFreeSpaceExW
    fn.argtypes = [
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    fn.restype = ctypes.c_int
    ok = fn(str(root), ctypes.byref(free_available), ctypes.byref(total), ctypes.byref(total_free))
    if not ok:
        return None
    return {
        "total_bytes": total.value,
        "free_bytes": total_free.value,
        "available_to_caller_bytes": free_available.value,
    }


def _file_identity(st: os.stat_result) -> tuple[int, int] | None:
    # st_ino/st_dev allow best-effort hard-link de-duplication on NTFS.
    ino = getattr(st, "st_ino", 0)
    dev = getattr(st, "st_dev", 0)
    if ino and dev:
        return int(dev), int(ino)
    return None


def classify_path(path: Path) -> str:
    p = str(path).lower().replace("/", "\\")
    name = path.name.lower()

    if "\\windows\\winsxs" in p:
        return "Windows 组件存储（需 DISM 分析）"
    if "\\windows\\softwaredistribution\\download" in p:
        return "Windows 更新下载缓存（待规则验证）"
    if "\\windows\\temp" in p or "\\appdata\\local\\temp" in p:
        return "临时文件（待规则验证）"
    if "\\users\\" in p and "\\appdata\\" in p:
        if any(x in p for x in ("\\wechat", "\\tencent", "\\qq")):
            return "微信/QQ 数据（必须区分缓存与用户资料）"
        return "用户应用数据（需逐应用识别）"
    if "\\program files" in p or "\\program files (x86)" in p:
        return "软件安装目录（不可直接搬迁）"
    if "\\users\\" in p and any(x in p for x in ("\\desktop", "\\downloads", "\\documents", "\\videos", "\\pictures")):
        return "个人文件（默认保护）"
    if name.endswith((".msi", ".exe", ".zip", ".7z", ".rar", ".iso")):
        return "安装包/压缩包（需用户确认）"
    return "其他文件/目录（待识别）"


@dataclass
class ScanError:
    path: str
    error: str


class DriveScanner:
    def __init__(self, root: str = r"C:\\", skip_names: set[str] | None = None):
        self.root = Path(root)
        self.skip_names = set(skip_names or DEFAULT_SKIP_NAMES)
        self.errors: list[ScanError] = []
        self.unique_ids: set[tuple[int, int]] = set()
        self.logical_bytes = 0
        self.unique_bytes = 0
        self.file_count = 0
        self.directory_count = 0
        self.skipped_reparse = 0
        self.category_bytes: dict[str, int] = defaultdict(int)
        self.category_files: dict[str, int] = defaultdict(int)
        self.directory_bytes: dict[str, int] = defaultdict(int)
        self.largest_files: list[dict[str, Any]] = []
        self._largest_heap: list[tuple[int, int, dict[str, Any]]] = []
        self._largest_sequence = 0
        self.started = 0.0

    def _add_file(self, path: Path, st: os.stat_result) -> None:
        size = int(st.st_size)
        self.logical_bytes += size
        self.file_count += 1
        ident = _file_identity(st)
        if ident is None or ident not in self.unique_ids:
            self.unique_bytes += size
            if ident is not None:
                self.unique_ids.add(ident)

        category = classify_path(path)
        self.category_bytes[category] += size
        self.category_files[category] += 1

        # Keep only the largest 100 files using O(log N) heap updates.
        # The previous per-file full sort became expensive on large volumes.
        if len(self._largest_heap) >= 100 and size <= self._largest_heap[0][0]:
            return
        from datetime import datetime, timezone
        try:
            modified = datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError):
            modified = None
        item = {
            "path": str(path),
            "size_bytes": size,
            "modified_at": modified,
        }
        self._largest_sequence += 1
        heap_item = (size, self._largest_sequence, item)
        if len(self._largest_heap) < 100:
            heapq.heappush(self._largest_heap, heap_item)
        elif size > self._largest_heap[0][0]:
            heapq.heapreplace(self._largest_heap, heap_item)

    def scan(self, progress_callback: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
        self.started = time.time()
        if not self.root.exists() or not self.root.is_dir():
            raise FileNotFoundError(f"扫描根目录不可用: {self.root}")

        stack = [self.root]
        processed_entries = 0
        last_progress_at = self.started
        while stack:
            current = stack.pop()
            try:
                entries = scandir_entries(current, scanner=os.scandir)
            except OSError as exc:
                self.errors.append(ScanError(str(current), repr(exc)))
                continue

            for entry in entries:
                processed_entries += 1
                now = time.time()
                if progress_callback and (
                    processed_entries == 1
                    or processed_entries % 500 == 0
                    or now - last_progress_at >= 0.75
                ):
                    try:
                        progress_callback({
                            "current_path": str(current),
                            "processed_entries": processed_entries,
                            "file_count": self.file_count,
                            "directory_count": self.directory_count,
                            "error_count": len(self.errors),
                            "elapsed_seconds": round(now - self.started, 1),
                        })
                    except Exception:
                        # UI observers must never abort a read-only scan.
                        pass
                    last_progress_at = now
                path = Path(entry.path)
                try:
                    st = entry_stat(entry, follow_symlinks=False)
                except OSError as exc:
                    self.errors.append(ScanError(str(path), repr(exc)))
                    continue

                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name in self.skip_names:
                            continue
                        if _is_reparse_point(path, st):
                            self.skipped_reparse += 1
                            continue
                        self.directory_count += 1
                        stack.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        self._add_file(path, st)
                except (OSError, OverflowError, ValueError) as exc:
                    self.errors.append(ScanError(str(path), repr(exc)))

        elapsed = time.time() - self.started
        self.largest_files = [
            item for _, _, item in sorted(
                self._largest_heap, key=lambda entry: (entry[0], entry[1]), reverse=True
            )
        ]
        if progress_callback:
            try:
                progress_callback({
                    "current_path": str(self.root),
                    "processed_entries": processed_entries,
                    "file_count": self.file_count,
                    "directory_count": self.directory_count,
                    "error_count": len(self.errors),
                    "elapsed_seconds": round(elapsed, 1),
                    "complete": True,
                })
            except Exception:
                pass
        usage = _disk_usage_windows(self.root)
        if usage is None:
            try:
                import shutil
                du = shutil.disk_usage(self.root)
                usage = {
                    "total_bytes": du.total,
                    "free_bytes": du.free,
                    "available_to_caller_bytes": du.free,
                }
            except OSError as exc:
                self.errors.append(ScanError(str(self.root), repr(exc)))
                usage = {}

        return {
            "product": "C Drive Master",
            "stage": "G0-read-only-scan-alpha",
            "root": str(self.root),
            "platform": platform.platform(),
            "scan_seconds": round(elapsed, 2),
            "volume": usage,
            "totals": {
                "logical_file_bytes": self.logical_bytes,
                "best_effort_unique_file_bytes": self.unique_bytes,
                "file_count": self.file_count,
                "directory_count": self.directory_count,
                "skipped_reparse_directories": self.skipped_reparse,
                "error_count": len(self.errors),
            },
            "categories": [
                {"name": k, "size_bytes": v, "file_count": self.category_files[k]}
                for k, v in sorted(self.category_bytes.items(), key=lambda kv: kv[1], reverse=True)
            ],
            "largest_files": self.largest_files,
            "errors_sample": [asdict(e) for e in self.errors[:500]],
            "notes": [
                "只读扫描；未删除、移动、压缩或修改文件。",
                "逻辑文件大小不等于可释放空间。",
                "硬链接去重为尽力而为；应以卷级可用空间变化验证真实释放量。",
                "重解析点目录已跳过，避免循环和重复扫描。",
                "WinSxS 必须使用 DISM 分析，不能直接删除。",
            ],
        }


def save_report(report: dict[str, Any], output: str) -> None:
    Path(output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
