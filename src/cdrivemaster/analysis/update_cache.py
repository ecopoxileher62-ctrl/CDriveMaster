from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return True
    attrs = int(getattr(st, "st_file_attributes", 0))
    return path.is_symlink() or bool(attrs & 0x400)


def _measure_tree(path: Path, max_entries: int = 500_000) -> dict:
    files = directories = total = errors = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            errors += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if int(getattr(st, "st_file_attributes", 0)) & 0x400:
                                errors += 1
                                continue
                            directories += 1
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            if int(getattr(st, "st_file_attributes", 0)) & 0x400:
                                errors += 1
                                continue
                            files += 1
                            total += int(st.st_size)
                        if files + directories >= max_entries:
                            return {
                                "bytes": total, "files": files, "directories": directories,
                                "errors": errors, "truncated": True
                            }
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
    return {"bytes": total, "files": files, "directories": directories,
            "errors": errors, "truncated": False}


def _query_service(name: str) -> dict:
    if os.name != "nt":
        return {"name": name, "status": "UNSUPPORTED_PLATFORM", "state": "UNKNOWN", "read_only": True}
    exe = shutil.which("sc.exe") or "sc.exe"
    try:
        cp = subprocess.run(
            [exe, "query", name], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15,
            shell=False, check=False
        )
        output = (cp.stdout or cp.stderr)[-3000:]
        import re
        match = re.search(r"STATE\s*:\s*\d+\s+([A-Z_]+)", output, re.IGNORECASE)
        state = match.group(1).upper() if match else "UNKNOWN"
        return {
            "name": name,
            "status": "QUERY_OK" if cp.returncode == 0 else "QUERY_FAILED",
            "state": state,
            "output": output,
            "read_only": True,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"name": name, "status": "ERROR", "state": "UNKNOWN",
                "error": repr(exc), "read_only": True}


def _query_pending_reboot() -> dict:
    """Read common Windows pending-reboot indicators; never changes registry."""
    if os.name != "nt":
        return {"status": "UNSUPPORTED_PLATFORM", "pending": None, "indicators": []}
    indicators = []
    try:
        import winreg
        checks = [
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
             None),
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
             None),
            (winreg.HKEY_LOCAL_MACHINE,
             r"SYSTEM\CurrentControlSet\Control\Session Manager",
             "PendingFileRenameOperations"),
        ]
        for hive, key, value_name in checks:
            try:
                with winreg.OpenKey(hive, key) as handle:
                    if value_name is None:
                        indicators.append(key)
                    else:
                        value, _ = winreg.QueryValueEx(handle, value_name)
                        if value:
                            indicators.append(key + "\\" + value_name)
            except FileNotFoundError:
                continue
            except OSError:
                return {"status": "PARTIAL", "pending": None, "indicators": indicators}
        return {"status": "CHECKED", "pending": bool(indicators), "indicators": indicators}
    except (ImportError, OSError):
        return {"status": "ERROR", "pending": None, "indicators": indicators}


def _service_blocks_cleanup(service: dict) -> bool:
    return service.get("status") != "QUERY_OK" or service.get("state") != "STOPPED"


def build_update_cache_report(
    windows_root: str | None = None,
    *,
    service_query=_query_service,
    pending_reboot_query=_query_pending_reboot,
) -> dict:
    """Read-only Windows Update cache assessment; never stops services or deletes files."""
    if windows_root is None:
        windows_root = os.environ.get("WINDIR", "C:/Windows")
    target = Path(windows_root) / "SoftwareDistribution" / "Download"
    exists = target.exists()
    if exists and not _is_reparse(target):
        measured = _measure_tree(target)
        target_state = "ACCESSIBLE"
    elif exists:
        measured = {"bytes": 0, "files": 0, "directories": 0, "errors": 1, "truncated": False}
        target_state = "REPARSE_POINT_BLOCKED"
    else:
        measured = {"bytes": 0, "files": 0, "directories": 0, "errors": 0, "truncated": False}
        target_state = "MISSING"

    services = [service_query("wuauserv"), service_query("BITS")]
    pending = pending_reboot_query()
    service_blockers = [x["name"] for x in services if _service_blocks_cleanup(x)]
    if not exists:
        assessment = "NO_CACHE_DIRECTORY"
    elif target_state != "ACCESSIBLE" or measured["errors"] or measured["truncated"]:
        assessment = "INCOMPLETE_OR_UNSAFE_SCAN"
    elif pending.get("pending") is not False:
        assessment = "PENDING_REBOOT_OR_UNKNOWN"
    elif service_blockers:
        assessment = "UPDATE_SERVICES_ACTIVE_OR_UNKNOWN"
    else:
        assessment = "QUIESCENT_CANDIDATE_REQUIRES_FRESH_CONFIRMATION"

    return {
        "schema": "cdrivemaster.windows-update-cache-report.v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": str(target),
        "target_state": target_state,
        "exists": exists,
        "measurement": measured,
        "services": services,
        "service_blockers": service_blockers,
        "pending_reboot": pending,
        "assessment": assessment,
        "read_only": True,
        "execution_performed": False,
        "cleanup_enabled": False,
        "risk": "中",
        "recommendation": (
            "仅在目标目录完整可读、Windows Update/BITS 服务明确停止、且无待重启标记时，"
            "才可进入后续专项清理设计；执行前仍需重新检查更新任务状态并采用 Windows 支持的维护流程。"
        ),
        "warning": (
            "目录大小不是保证可释放量；部分文件可能被占用或属于正在进行的更新。"
            "本报告绝不停止服务、不删除或重命名目录，也不把候选体量视为可回收量。"
        ),
    }
