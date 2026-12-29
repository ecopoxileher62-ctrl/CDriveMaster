from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def _run_query(label: str, argv: list[str], timeout: int = 45) -> dict:
    """
    Run a fixed, read-only Windows diagnostic command.
    No shell, no user-provided command fragments, no cleanup switches.
    """
    if os.name != "nt":
        return {"name": label, "status": "UNSUPPORTED_PLATFORM", "read_only": True}
    exe = shutil.which(argv[0])
    if not exe:
        return {"name": label, "status": "TOOL_NOT_FOUND", "read_only": True}
    try:
        cp = subprocess.run(
            [exe, *argv[1:]],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
        return {
            "name": label,
            "status": "OK" if cp.returncode == 0 else "COMMAND_FAILED",
            "exit_code": cp.returncode,
            "stdout": cp.stdout[-12000:],
            "stderr": cp.stderr[-3000:],
            "read_only": True,
        }
    except subprocess.TimeoutExpired:
        return {"name": label, "status": "TIMEOUT", "read_only": True}
    except OSError as exc:
        return {"name": label, "status": "ERROR", "error": repr(exc), "read_only": True}


def _hibernation_file(root: str = r"C:\\") -> dict:
    path = Path(root) / "hiberfil.sys"
    try:
        st = path.stat()
        return {"exists": True, "size_bytes": int(st.st_size), "read_only": True}
    except FileNotFoundError:
        return {"exists": False, "size_bytes": 0, "read_only": True}
    except OSError as exc:
        return {"exists": None, "size_bytes": None, "error": repr(exc), "read_only": True}


def analyze_windows_system(root: str = r"C:\\") -> dict:
    """
    G3.1 read-only Windows system-space diagnostics.
    Does not run DISM cleanup, powercfg changes, VSS resize/delete, restore-point
    deletion, Windows Update cleanup, or any file deletion.
    """
    queries = [
        ("Windows 组件存储分析", ["dism.exe", "/Online", "/Cleanup-Image", "/AnalyzeComponentStore"], 90),
        ("电源与休眠能力查询", ["powercfg.exe", "/a"], 20),
        ("卷影副本空间使用", ["vssadmin.exe", "list", "shadowstorage"], 30),
        ("系统还原点查询", [
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "Get-ComputerRestorePoint | Select-Object SequenceNumber,Description,CreationTime,RestorePointType | ConvertTo-Json -Compress"
        ], 30),
        ("Windows更新下载缓存目录", [
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
            "$p=Join-Path $env:windir 'SoftwareDistribution\\Download'; "
            "if(Test-Path -LiteralPath $p){Get-ChildItem -LiteralPath $p -Force -File -ErrorAction SilentlyContinue | "
            "Measure-Object -Property Length -Sum | ConvertTo-Json -Compress}else{'NOT_FOUND'}"
        ], 30),
    ]
    results = []
    for label, argv, timeout in queries:
        results.append(_run_query(label, argv, timeout))

    return {
        "stage": "G3.1-windows-system-diagnostics",
        "read_only": True,
        "hibernation_file": _hibernation_file(root),
        "diagnostics": results,
        "forbidden_operations_performed": [],
        "safety_notice": (
            "本报告只查询系统状态和空间占用，不执行任何清理或配置更改。"
            "组件存储、休眠文件、卷影副本、系统还原点和更新缓存均可能影响系统恢复或功能；"
            "必须结合机器用途、恢复策略和用户明确选择，不能仅凭占用大小自动删除。"
        ),
        "next_step": (
            "根据诊断结果展示可选治理项、预计释放量、功能影响和恢复方式；"
            "只有用户逐项确认并通过 Windows 真机测试后，才允许实现执行操作。"
        ),
    }
