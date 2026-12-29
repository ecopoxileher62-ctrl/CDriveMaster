from __future__ import annotations

import ctypes
import importlib.util
import os
import platform
import shutil
import sys
from pathlib import Path


def _check(name: str, status: str, detail: str, *, required: bool = False) -> dict:
    return {"name": name, "status": status, "detail": detail, "required": required}


def run_environment_self_check(root: str = "C:/") -> dict:
    """Read-only preflight for packaging/runtime readiness; never changes the host."""
    checks: list[dict] = []
    is_windows = platform.system() == "Windows"
    checks.append(_check(
        "操作系统",
        "PASS" if is_windows else "UNSUPPORTED",
        f"{platform.system()} {platform.release()}；正式目标为 Windows 10/11。",
        required=True,
    ))

    version_ok = sys.version_info >= (3, 11)
    checks.append(_check(
        "Python 版本",
        "PASS" if version_ok else "FAIL",
        f"{sys.version.split()[0]}；要求 Python 3.11 或更高版本。",
        required=True,
    ))

    try:
        import tkinter  # noqa: F401
        tkinter_status = "PASS"
        tkinter_detail = "Tkinter 可导入。"
    except Exception as exc:
        tkinter_status = "FAIL"
        tkinter_detail = f"Tkinter 不可用：{exc!r}"
    checks.append(_check("桌面界面依赖", tkinter_status, tkinter_detail, required=True))

    try:
        usage = shutil.disk_usage(root)
        disk_status = "PASS"
        disk_detail = (
            f"{root} 可访问；总容量 {usage.total} 字节，"
            f"可用 {usage.free} 字节。"
        )
    except (OSError, ValueError) as exc:
        disk_status = "FAIL"
        disk_detail = f"无法读取目标卷：{exc!r}"
    checks.append(_check("目标卷访问", disk_status, disk_detail, required=True))

    package_root = Path(__file__).resolve().parents[1]
    required_modules = ("gui.py", "scanner.py", "__main__.py")
    missing = [name for name in required_modules if not (package_root / name).is_file()]
    checks.append(_check(
        "核心程序文件",
        "PASS" if not missing else "FAIL",
        "核心程序文件齐全。" if not missing else f"缺少：{', '.join(missing)}",
        required=True,
    ))

    commands = {}
    for command in ("powershell.exe", "dism.exe", "compact.exe", "vssadmin.exe"):
        commands[command] = shutil.which(command)
    available = [name for name, path in commands.items() if path]
    missing_commands = [name for name, path in commands.items() if not path]
    checks.append(_check(
        "Windows 管理命令",
        "PASS" if is_windows and not missing_commands else "WARNING",
        f"可用：{', '.join(available) or '无'}；未发现：{', '.join(missing_commands) or '无'}。"
        "不同功能会按需检查命令，不可用时应保持安全失败。",
        required=False,
    ))

    admin = None
    if is_windows:
        try:
            admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin = None
    checks.append(_check(
        "管理员权限",
        "PASS" if admin is True else "INFO" if admin is False else "UNKNOWN",
        "当前以管理员身份运行。" if admin is True else
        "当前不是管理员；普通扫描可继续，系统治理操作应在单项授权后请求提升。" if admin is False else
        "无法判断当前令牌权限。",
        required=False,
    ))

    required_failures = [
        item for item in checks
        if item["required"] and item["status"] not in {"PASS"}
    ]
    warnings = [item for item in checks if item["status"] in {"WARNING", "INFO", "UNKNOWN"}]
    return {
        "schema": "cdrivemaster.environment-self-check.v1",
        "product": "C Drive Master",
        "runtime": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "executable": sys.executable,
            "is_windows": is_windows,
        },
        "status": "READY_FOR_WINDOWS_SMOKE_TEST" if not required_failures and is_windows
                  else "BLOCKED" if required_failures or not is_windows else "READY_WITH_WARNINGS",
        "required_failure_count": len(required_failures),
        "warning_count": len(warnings),
        "checks": checks,
        "command_paths": commands,
        "read_only": True,
        "execution_performed": False,
        "notice": (
            "这是本机环境预检，不等同于 Windows 10/11 真机验收；"
            "不会修改系统设置、文件或服务。"
        ),
    }
