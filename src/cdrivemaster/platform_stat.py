from __future__ import annotations

import os
from pathlib import Path


def entry_stat(entry, *, follow_symlinks: bool = False):
    """Return a stat result with reliable file identity and link count on Windows.

    On Windows, ``DirEntry.stat()`` populates only size/timestamps/attributes;
    ``st_ino``, ``st_dev`` and ``st_nlink`` are all 0.  Callers that rely on
    hard-link detection or physical-file identity must use a real stat call.
    """
    if os.name == "nt":
        return Path(entry.path).stat(follow_symlinks=follow_symlinks)
    return entry.stat(follow_symlinks=follow_symlinks)
