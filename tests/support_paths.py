from __future__ import annotations

import tempfile
from contextlib import contextmanager
from pathlib import Path

PROTECTED_SEGMENTS = {
    "appdata", "windows", "program files", "program files (x86)",
    "programdata", "documents", "desktop", "downloads",
    "onedrive", "system volume information", "$recycle.bin",
}


def _is_clean_base(path: str | Path) -> bool:
    parts = {part.casefold() for part in Path(path).parts}
    return not (parts & PROTECTED_SEGMENTS)


@contextmanager
def clean_temp_dir():
    """TemporaryDirectory outside protected path segments.

    On Windows the default temp dir lives inside AppData, which the product
    intentionally protects.  Test fixtures that exercise protection rules need
    a sandbox directory that is not itself inside a protected segment.
    """
    candidates = [None]
    if Path(r"C:\Users\Public").is_dir():
        candidates.append(r"C:\Users\Public")
    for drive in ("C:\\", "D:\\"):
        if Path(drive).is_dir():
            candidates.append(drive)
    last_error = None
    for base in candidates:
        try:
            handle = tempfile.TemporaryDirectory(dir=base)
        except OSError as exc:
            last_error = exc
            continue
        if _is_clean_base(handle.name):
            try:
                yield Path(handle.name)
            finally:
                handle.cleanup()
            return
        handle.cleanup()
    raise RuntimeError(f"无法创建位于非保护路径下的临时目录：{last_error!r}")
