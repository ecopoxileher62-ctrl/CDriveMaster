"""Windows long-path helpers.

Win32 rejects file system paths longer than ``MAX_PATH`` (260 characters)
unless the path uses the ``\\\\?\\`` extended prefix.  Deep user profiles
(``C:\\Users\\<name>\\AppData\\...``) plus application cache trees regularly
exceed that limit, and the plain ``os`` calls then fail with
``FileNotFoundError`` even though the files exist.

Every directory walk in this project therefore goes through these helpers so
that long paths are read instead of silently skipped.
"""
from __future__ import annotations

import contextlib
import os
from pathlib import Path

MAX_PATH = 260
EXTENDED_PREFIX = "\\\\?\\"


def is_windows() -> bool:
    return os.name == "nt"


def extended_path(path: str | os.PathLike) -> str:
    """Return an absolute Win32 path that survives the MAX_PATH limit."""
    text = os.fspath(path)
    if not is_windows():
        return text
    if text.startswith(EXTENDED_PREFIX):
        return text
    if not os.path.isabs(text):
        text = os.path.abspath(text)
    return EXTENDED_PREFIX + text.replace("/", "\\")


def strip_extended(path: str | os.PathLike) -> str:
    """Return the display form of a path (without the extended prefix)."""
    text = os.fspath(path)
    if text.startswith(EXTENDED_PREFIX):
        return text[len(EXTENDED_PREFIX):]
    return text


def needs_long_path(path: str | os.PathLike) -> bool:
    """True when the plain path form exceeds the classic MAX_PATH limit."""
    return len(strip_extended(path)) >= MAX_PATH


def stat_path(path: str | os.PathLike, *, follow_symlinks: bool = True) -> os.stat_result:
    """``os.stat`` that also works for paths longer than MAX_PATH."""
    if not is_windows():
        return os.stat(os.fspath(path), follow_symlinks=follow_symlinks)
    return os.stat(extended_path(path), follow_symlinks=follow_symlinks)


def lstat_path(path: str | os.PathLike) -> os.stat_result:
    """``os.lstat`` that also works for paths longer than MAX_PATH."""
    if not is_windows():
        return os.lstat(os.fspath(path))
    return os.lstat(extended_path(path))


def is_reparse_point(path: str | os.PathLike) -> bool:
    """True when the entry is a reparse point (junctions, symlinks, mount points)."""
    try:
        attributes = int(getattr(lstat_path(path), "st_file_attributes", 0))
    except OSError:
        return True
    return bool(attributes & 0x400)


def is_file(path: str | os.PathLike) -> bool:
    try:
        return stat_path(path, follow_symlinks=False).st_mode & 0o170000 == 0o100000
    except OSError:
        return False


def is_dir(path: str | os.PathLike) -> bool:
    try:
        return stat_path(path, follow_symlinks=False).st_mode & 0o170000 == 0o040000
    except OSError:
        return False


def exists(path: str | os.PathLike) -> bool:
    try:
        stat_path(path, follow_symlinks=False)
        return True
    except OSError:
        return False


def scandir_entries(path: str | os.PathLike, scanner=None) -> list[os.DirEntry]:
    """List directory entries for a directory, including long paths.

    The plain form is tried first so that callers keep readable paths; only
    when Win32 rejects the path because of ``MAX_PATH`` is the extended form
    used as a fallback.
    """
    scan = scanner or os.scandir
    try:
        with scan(os.fspath(path)) as iterator:
            return list(iterator)
    except OSError:
        if not is_windows():
            raise
        with scan(extended_path(path)) as iterator:
            return list(iterator)


def ensure_directory(path: str | os.PathLike) -> Path:
    """Create a directory (including parents) even for long paths."""
    if is_windows():
        os.makedirs(extended_path(path), exist_ok=True)
        return Path(os.fspath(path))
    target = Path(os.fspath(path))
    target.mkdir(parents=True, exist_ok=True)
    return target


@contextlib.contextmanager
def scandir_context(path: str | os.PathLike, scanner=None):
    """``with scandir_context(path) as entries`` that also handles long paths."""
    entries = scandir_entries(path, scanner=scanner)
    yield entries
