"""SketchUp session leftovers, never a whole-folder cleanup."""
import os
import re
import stat
import time
from pathlib import Path
from .profiles import _has_reparse_ancestor

CATEGORY = "sketchup_session_temp"


def locations():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    if not local.is_absolute() or _has_reparse_ancestor(local):
        return
    yield local / "Temp/SKETCHUP"
    base = local / "SketchUp"
    if _has_reparse_ancestor(base):
        return
    try:
        for version in base.iterdir():
            if re.fullmatch("SketchUp ?20[0-9]{2}", version.name, re.I):
                yield version / "SketchUp/working/SKETCHUP"
    except OSError:
        return


def eligible(path):
    name = path.name.casefold()
    if path.suffix.lower() not in {".tmp", ".cache"} or any(
        token in name for token in ("recover", "autosave", "backup", ".skp", ".skb", "恢复", "备份", "自动保存")
    ):
        return False
    st = path.lstat()
    valid = (stat.S_ISREG(st.st_mode) and st.st_nlink == 1
            and not getattr(st, "st_file_attributes", 0) & 0x400
            and 0 < st.st_mtime <= time.time() - 86400)

    if not valid:
        return False
    with path.open("rb") as stream:
        header = stream.read(128).replace(b"\x00", b"").lower()
    return b"sketchup model" not in header


def candidates():
    for root in locations():
        try:
            if _has_reparse_ancestor(root) or not root.is_dir():
                continue
            sizes = [p.lstat().st_size for p in root.iterdir() if eligible(p)]
            if sizes:
                yield dict(application="SketchUp · 模型临时文件", category=CATEGORY,
                           path=str(root), risk="MEDIUM", migration_candidate=False,
                           automatic_migration_enabled=False, session_bytes=sum(sizes),
                           notes=f"{len(sizes)} 个超过 24 小时的临时文件。先保存模型并退出 SU，核对预检清单。仅处理本层 .tmp 和 .cache，不进入恢复目录。")
        except OSError:
            continue


def check_source(path):
    if path not in set(locations()) or _has_reparse_ancestor(path) or not path.is_dir():
        raise ValueError("SketchUp 工作目录已改变，请重新扫描")
    if os.name != "nt":
        raise RuntimeError("需要在 Windows 核对 SketchUp 进程")
    import subprocess
    tool = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    output = subprocess.run([str(tool), "/FO", "CSV", "/NH"], timeout=12,
                            capture_output=True, check=True).stdout.lower()
    if b'"' not in output or b'sketchup.exe' in output or b'layout.exe' in output:
        raise RuntimeError("请保存模型并退出 SketchUp 和 LayOut 后再检查")
