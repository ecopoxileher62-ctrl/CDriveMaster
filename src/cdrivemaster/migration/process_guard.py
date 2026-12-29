from __future__ import annotations

import os
from pathlib import Path


def _normalise(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def check_directory_in_use(directory: str, psutil_module=None) -> dict:
    """
    Conservative process-usage probe.

    Uses psutil open-file handles and command lines when available. It does not
    terminate processes. If psutil is missing or process enumeration is incomplete,
    the result is UNKNOWN and must block an automated path switch.
    """
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("目标必须是已存在目录")

    if psutil_module is None:
        try:
            import psutil as psutil_module
        except ImportError:
            return {
                "status": "UNKNOWN",
                "safe_to_switch": False,
                "directory": str(root),
                "matches": [],
                "errors": ["未安装 psutil，无法可靠检查进程占用"],
                "notice": "未知状态按不安全处理；不会尝试关闭进程。",
            }

    matches = []
    errors = []
    inaccessible = 0
    root_norm = _normalise(str(root))
    processes = None

    try:
        processes = psutil_module.process_iter(
            attrs=["pid", "name", "exe", "cmdline", "open_files"],
            ad_value=None,
        )
        for proc in processes:
            try:
                info = proc.info
                pid = info.get("pid")
                name = info.get("name") or ""
                exe = info.get("exe") or ""
                cmdline = info.get("cmdline") or []
                open_files = info.get("open_files") or []

                reasons = []
                for f in open_files:
                    candidate = getattr(f, "path", None) or str(f)
                    try:
                        if os.path.commonpath([root_norm, _normalise(candidate)]) == root_norm:
                            reasons.append("存在目录内打开文件")
                            break
                    except (ValueError, OSError):
                        continue

                # A process command line referencing the directory is a warning,
                # not proof of an open handle; still block automatic switch.
                cmd_text = " ".join(str(x) for x in cmdline)
                if root_norm.casefold() in _normalise(cmd_text).casefold():
                    reasons.append("进程命令行引用该目录")

                exe_norm = _normalise(exe) if exe else ""
                if exe_norm:
                    try:
                        if os.path.commonpath([root_norm, exe_norm]) == root_norm:
                            reasons.append("进程可执行文件位于该目录")
                    except (ValueError, OSError):
                        pass

                if reasons:
                    matches.append({
                        "pid": pid,
                        "name": name,
                        "reasons": sorted(set(reasons)),
                    })
            except (psutil_module.AccessDenied, psutil_module.NoSuchProcess, psutil_module.ZombieProcess):
                inaccessible += 1
            except Exception as exc:
                errors.append(repr(exc))
    except Exception as exc:
        errors.append(f"进程枚举失败：{exc!r}")

    if errors or inaccessible:
        status = "UNKNOWN"
        safe = False
    elif matches:
        status = "IN_USE"
        safe = False
    else:
        status = "NO_MATCHING_PROCESS"
        safe = True

    return {
        "status": status,
        "safe_to_switch": safe,
        "directory": str(root),
        "matches": matches,
        "inaccessible_process_count": inaccessible,
        "errors": errors,
        "notice": (
            "仅检查可见进程的打开文件/命令行，不会关闭进程。Windows 上仍可能存在"
            "权限不可见句柄；正式切换还应结合 Restart Manager/管理员权限复核。"
        ),
    }
