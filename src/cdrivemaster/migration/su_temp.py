"""SketchUp session leftovers, never a whole-folder cleanup."""
import os
import re
import stat
import time
from pathlib import Path
from .profiles import _has_reparse_ancestor

CATEGORY = "sketchup_session_temp"


RECENT = "sketchup_session_recent"


def locations():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    if not local.is_absolute() or _has_reparse_ancestor(local):
        return
    temps = {local / "Temp"}
    for key in ("TEMP", "TMP"):
        raw = Path(os.environ.get(key, ""))
        if raw.is_absolute() and raw.name.lower() == "temp" and ".." not in raw.parts and not _has_reparse_ancestor(raw):
            temps.add(raw)
    for temp in temps:
        yield temp / "SKETCHUP"
    base = local / "SketchUp"
    if _has_reparse_ancestor(base):
        return
    try:
        for version in base.iterdir():
            if re.fullmatch("SketchUp ?20[0-9]{2}", version.name, re.I):
                yield version / "SketchUp/working/SKETCHUP"
    except OSError:
        return


def eligible(path, recent=False):
    name = path.name.casefold()
    if path.suffix.lower() not in {".tmp", ".cache"} or any(
        token in name for token in ("recover", "autosave", "backup", ".skp", ".skb", "恢复", "备份", "自动保存")
    ):
        return False
    st = path.lstat()
    valid = (stat.S_ISREG(st.st_mode) and st.st_nlink == 1
            and not getattr(st, "st_file_attributes", 0) & 0x400
            and 0 < st.st_mtime <= time.time() - (0 if recent else 86400))

    if not valid:
        return False
    with path.open("rb") as stream:
        header = stream.read(128).replace(b"\x00", b"").lower()
    return b"sketchup model" not in header


def safe_subdir(name):
    return bool(re.fullmatch(r"(?:cache|temp|tmp|session|sessions|[0-9]{1,10}|[a-f0-9]{8}-[a-f0-9-]{27})", name, re.I))


def inventory():
    rows, notes, seen = [], [], set()
    errors = recent_count = protected = total = 0
    stack = list(locations())
    while stack and len(seen) < 3000 and total < 100000:
        root = stack.pop()
        if root in seen:
            continue
        seen.add(root)
        try:
            if _has_reparse_ancestor(root):
                errors += 1
                continue
            if not root.is_dir():
                continue
            size = count = fresh = 0
            for path in root.iterdir():
                total += 1
                if total > 100000:
                    break
                try:
                    st = path.lstat()
                    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
                        errors += 1
                    elif stat.S_ISDIR(st.st_mode):
                        if safe_subdir(path.name):
                            stack.append(path)
                        else:
                            protected += 1
                    elif eligible(path, True):
                        count += 1
                        size += st.st_size
                        fresh += int(st.st_mtime > time.time()-86400)
                    else:
                        protected += 1
                except OSError:
                    errors += 1
            recent_count += fresh
            if len(notes) < 40:
                notes.append(f"{root} ｜ 临时文件 {count} 个，其中近 24 小时 {fresh} 个")
            if count:
                rows.append(dict(application="SketchUp · 模型临时文件", category=RECENT if fresh else CATEGORY,
                                 path=str(root), risk="MEDIUM", migration_candidate=False,
                                 automatic_migration_enabled=False, session_bytes=size,
                                 recent_count=fresh, file_count=count,
                                 notes=f"{count} 个临时文件，其中 {fresh} 个不足 24 小时。先保存模型并退出 SU，检查恢复文件和预检清单。"))
        except OSError:
            errors += 1
    if not notes:
        notes.append("没有读到 SU 工作目录，请核对文件实际路径。")
    notes.insert(0, f"SU 近 24 小时 {recent_count} 个，保护或未识别 {protected} 项，读取异常 {errors} 项"
                 + ("，扫描达到上限" if stack or total > 100000 else ""))
    return rows, notes


def candidates():
    for row in inventory()[0]:
        if row["recent_count"]:
            sizes = [p.stat().st_size for p in Path(row["path"]).iterdir() if eligible(p)]
            if not sizes:
                continue
            row.update(category=CATEGORY, session_bytes=sum(sizes), file_count=len(sizes), recent_count=0)
        yield row


def valid_location(path):
    return any(path.is_relative_to(root) and all(safe_subdir(n) for n in path.relative_to(root).parts)
               for root in locations())


def check_source(path):
    if not valid_location(path) or _has_reparse_ancestor(path) or not path.is_dir():
        raise ValueError("SketchUp 工作目录已改变，请重新扫描")
    if os.name != "nt":
        raise RuntimeError("需要在 Windows 核对 SketchUp 进程")
    import subprocess
    tool = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    output = subprocess.run([str(tool), "/FO", "CSV", "/NH"], timeout=12,
                            capture_output=True, check=True).stdout.lower()
    if b'"' not in output or b'sketchup.exe' in output or b'layout.exe' in output:
        raise RuntimeError("请保存模型并退出 SketchUp 和 LayOut 后再检查")
