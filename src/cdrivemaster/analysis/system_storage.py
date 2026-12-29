from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from .winre_integrity import inspect_winre_integrity


def _run_readonly(argv, *, runner=subprocess.run, timeout=30):
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        return {
            "status": "SUCCEEDED" if cp.returncode == 0 else "FAILED",
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-12000:],
            "stderr": (cp.stderr or "")[-4000:],
            "shell": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {"status": "TIMEOUT", "error": repr(exc), "shell": False}
    except OSError as exc:
        return {"status": "LAUNCH_FAILED", "error": repr(exc), "shell": False}


def _parse_pagefile_json(raw: str) -> list[dict]:
    if not raw.strip():
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError("Win32_PageFileUsage 返回格式异常")
    rows = []
    for item in data:
        if not isinstance(item, dict):
            continue
        rows.append({
            "name": str(item.get("Name", "")),
            "allocated_base_size_mb": _safe_int(item.get("AllocatedBaseSize")),
            "current_usage_mb": _safe_int(item.get("CurrentUsage")),
            "peak_usage_mb": _safe_int(item.get("PeakUsage")),
        })
    return rows


def _safe_int(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None



_SIZE_RE = __import__("re").compile(
    r"^\s*(?P<number>\d+(?:[.,]\d+)?)\s*(?P<unit>bytes?|b|kb|mb|gb|tb)\s*$",
    __import__("re").IGNORECASE,
)
_UNIT_BYTES = {
    "b": 1, "byte": 1, "bytes": 1,
    "kb": 1024, "mb": 1024**2, "gb": 1024**3, "tb": 1024**4,
}


def _parse_size_bytes(value: str) -> int | None:
    match = _SIZE_RE.match(value or "")
    if not match:
        return None
    number = match.group("number").replace(",", ".")
    try:
        return int(float(number) * _UNIT_BYTES[match.group("unit").lower()])
    except (ValueError, KeyError, OverflowError):
        return None


def parse_shadow_storage_output(raw: str) -> dict:
    """Parse English vssadmin list shadowstorage output; unknown locale stays unparsed."""
    rows = []
    current = {}
    labels = {
        "for volume": "for_volume",
        "shadow copy storage volume": "storage_volume",
        "used shadow copy storage space": "used_bytes",
        "allocated shadow copy storage space": "allocated_bytes",
        "maximum shadow copy storage space": "maximum_bytes",
    }
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith("for volume:"):
            if current:
                rows.append(current)
            current = {"for_volume": stripped.split(":", 1)[1].strip()}
            continue
        for prefix, key in labels.items():
            if key == "for_volume":
                continue
            if stripped.lower().startswith(prefix + ":"):
                value = stripped.split(":", 1)[1].strip()
                if key.endswith("_bytes"):
                    current[key] = _parse_size_bytes(value)
                    current[key + "_raw"] = value
                else:
                    current[key] = value
                break
    if current:
        rows.append(current)
    parsed_rows = []
    for row in rows:
        required = ("for_volume", "storage_volume", "used_bytes",
                    "allocated_bytes", "maximum_bytes")
        complete = all(row.get(key) is not None for key in required)
        parsed_rows.append({
            **row,
            "parsed": complete,
            "unknown_fields": [key for key in required if row.get(key) is None],
        })
    return {
        "status": "PARSED" if parsed_rows and all(x["parsed"] for x in parsed_rows)
                  else ("PARTIAL" if parsed_rows else "UNPARSED"),
        "entries": parsed_rows,
        "read_only": True,
        "notice": (
            "已解析卷影副本空间配额；减少配额可能导致 Windows 删除旧快照，当前不提供自动缩减。"
            if parsed_rows and all(x["parsed"] for x in parsed_rows)
            else "当前输出未能完整识别，可能是系统语言或 Windows 版本差异；不推断空间数值。"
        ),
    }


def build_system_storage_report(*, is_windows: bool | None = None, runner=subprocess.run) -> dict:
    """Read-only assessment of pagefile, hibernation capability and VSS shadow storage."""
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    report = {
        "schema": "cdrivemaster.system-storage-report.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "execution_performed": False,
        "cleanup_performed": False,
        "pagefile": {"status": "UNSUPPORTED_PLATFORM", "entries": []},
        "hibernation": {"status": "UNSUPPORTED_PLATFORM"},
        "shadow_storage": {"status": "UNSUPPORTED_PLATFORM"},
        "shadow_copies": {"status": "UNSUPPORTED_PLATFORM"},
        "restore_points": {"status": "UNSUPPORTED_PLATFORM", "entries": []},
        "pagefile_settings": {"status": "UNSUPPORTED_PLATFORM", "entries": []},
        "winre": {"status": "UNSUPPORTED_PLATFORM"},
        "hiberfil": {"status": "UNSUPPORTED_PLATFORM"},
        "safety": {
            "pagefile_auto_resize": "不建议为释放空间而关闭或随意缩小分页文件；可能影响内存提交能力和崩溃转储。",
            "hibernation": "关闭休眠会影响休眠功能，并可能影响快速启动；必须由用户明确选择。",
            "shadow_storage": "卷影副本/系统还原空间涉及恢复能力；本工具只读取，不删除、不调整配额。",
            "winre": "Windows 恢复环境和恢复分区是系统恢复链的一部分；只检测状态，不删除映像或分区。",
        },
    }
    if not windows:
        return report

    powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe") or "powershell.exe"
    ps_script = (
        "$ErrorActionPreference='Stop'; "
        "Get-CimInstance -ClassName Win32_PageFileUsage | "
        "Select-Object Name,AllocatedBaseSize,CurrentUsage,PeakUsage | "
        "ConvertTo-Json -Compress"
    )
    pagefile_result = _run_readonly(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", ps_script],
        runner=runner, timeout=30
    )
    pagefile = {
        "status": pagefile_result["status"],
        "entries": [],
        "command": "Get-CimInstance Win32_PageFileUsage",
        "raw_output": pagefile_result.get("stdout", ""),
        "error": pagefile_result.get("stderr") or pagefile_result.get("error"),
    }
    if pagefile_result["status"] == "SUCCEEDED":
        try:
            pagefile["entries"] = _parse_pagefile_json(pagefile_result.get("stdout", ""))
            pagefile["total_allocated_mb"] = sum(
                x["allocated_base_size_mb"] or 0 for x in pagefile["entries"]
            )
            pagefile["total_current_usage_mb"] = sum(
                x["current_usage_mb"] or 0 for x in pagefile["entries"]
            )
        except (ValueError, json.JSONDecodeError) as exc:
            pagefile["status"] = "PARSE_FAILED"
            pagefile["error"] = repr(exc)
    report["pagefile"] = pagefile

    # Current pagefile settings and Windows automatic-management policy.
    pagefile_config_script = (
        "$ErrorActionPreference='Stop'; "
        "$cs=Get-CimInstance -ClassName Win32_ComputerSystem | "
        "Select-Object AutomaticManagedPagefile; "
        "$pf=Get-CimInstance -ClassName Win32_PageFileSetting | "
        "Select-Object Name,InitialSize,MaximumSize; "
        "[pscustomobject]@{AutomaticManagedPagefile=$cs.AutomaticManagedPagefile; "
        "PageFileSettings=@($pf)} | ConvertTo-Json -Depth 4 -Compress"
    )
    config_result = _run_readonly(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", pagefile_config_script],
        runner=runner, timeout=30
    )
    config = {
        "status": config_result["status"],
        "automatic_managed": None,
        "entries": [],
        "command": "Win32_ComputerSystem + Win32_PageFileSetting",
        "error": config_result.get("stderr") or config_result.get("error"),
    }
    if config_result["status"] == "SUCCEEDED":
        try:
            raw_config = json.loads(config_result.get("stdout") or "{}")
            if isinstance(raw_config, dict):
                config["automatic_managed"] = raw_config.get("AutomaticManagedPagefile")
                raw_entries = raw_config.get("PageFileSettings") or []
                if isinstance(raw_entries, dict):
                    raw_entries = [raw_entries]
                if isinstance(raw_entries, list):
                    config["entries"] = [{
                        "name": str(x.get("Name", "")),
                        "initial_size_mb": _safe_int(x.get("InitialSize")),
                        "maximum_size_mb": _safe_int(x.get("MaximumSize")),
                    } for x in raw_entries if isinstance(x, dict)]
        except (ValueError, json.JSONDecodeError, TypeError) as exc:
            config["status"] = "PARSE_FAILED"
            config["error"] = repr(exc)
    report["pagefile_settings"] = config

    powercfg = shutil.which("powercfg.exe") or "powercfg.exe"
    report["hibernation"] = {
        **_run_readonly([powercfg, "/a"], runner=runner, timeout=30),
        "command": "powercfg /a",
        "note": "只读取可用睡眠状态；休眠文件实际大小另由 hibernation 模块读取。",
    }

    vssadmin = shutil.which("vssadmin.exe") or "vssadmin.exe"
    shadow_storage_result = _run_readonly(
        [vssadmin, "list", "shadowstorage"], runner=runner, timeout=60
    )
    shadow_parsed = (
        parse_shadow_storage_output(shadow_storage_result.get("stdout", ""))
        if shadow_storage_result["status"] == "SUCCEEDED"
        else {"status": "UNAVAILABLE", "entries": [], "notice": "命令未成功执行，无法解析。"}
    )
    report["shadow_storage"] = {
        **shadow_storage_result,
        "parse_status": shadow_parsed.get("status"),
        "entries": shadow_parsed.get("entries", []),
        "parse_notice": shadow_parsed.get("notice", ""),
        "command": "vssadmin list shadowstorage",
        "note": "仅列出卷影副本存储关联卷、已用/分配/最大空间；未修改配额或删除还原点。",
    }
    report["shadow_copies"] = {
        **_run_readonly([vssadmin, "list", "shadows"], runner=runner, timeout=60),
        "command": "vssadmin list shadows",
        "note": "只枚举现有卷影副本，不删除任何快照。",
    }

    restore_script = (
        "$ErrorActionPreference='Stop'; "
        "Get-ComputerRestorePoint | "
        "Select-Object SequenceNumber,Description,CreationTime,RestorePointType | "
        "ConvertTo-Json -Depth 3 -Compress"
    )
    restore_result = _run_readonly(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", restore_script],
        runner=runner, timeout=45
    )
    restore_points = {"status": restore_result["status"], "entries": [],
                      "command": "Get-ComputerRestorePoint",
                      "error": restore_result.get("stderr") or restore_result.get("error")}
    if restore_result["status"] == "SUCCEEDED":
        try:
            raw_points = json.loads(restore_result.get("stdout") or "[]")
            if isinstance(raw_points, dict):
                raw_points = [raw_points]
            if isinstance(raw_points, list):
                restore_points["entries"] = [x for x in raw_points if isinstance(x, dict)]
        except (ValueError, json.JSONDecodeError) as exc:
            restore_points["status"] = "PARSE_FAILED"
            restore_points["error"] = repr(exc)
    report["restore_points"] = restore_points

    reagentc = shutil.which("reagentc.exe") or "reagentc.exe"
    report["winre"] = {
        **inspect_winre_integrity(runner=runner, timeout=60, is_windows=windows),
        "command": "reagentc /info + Get-Partition/Get-Volume",
        "note": "只读取 WinRE 状态、恢复分区类型/容量及可确认的映像状态；不启用/禁用 WinRE，不修改恢复分区。",
    }

    hiberfil_path = Path("C:/hiberfil.sys")
    try:
        hiberfil_stat = hiberfil_path.stat()
        report["hiberfil"] = {
            "status": "FOUND", "path": str(hiberfil_path),
            "size_bytes": int(hiberfil_stat.st_size), "read_only": True,
        }
    except FileNotFoundError:
        report["hiberfil"] = {
            "status": "NOT_FOUND", "path": str(hiberfil_path),
            "size_bytes": 0, "read_only": True,
        }
    except OSError as exc:
        report["hiberfil"] = {
            "status": "UNAVAILABLE", "path": str(hiberfil_path),
            "size_bytes": None, "error": repr(exc), "read_only": True,
        }

    report["restore_safety"] = {
        "restore_point_count": len(restore_points["entries"]),
        "winre_must_be_preserved": True,
        "no_restore_points_deleted": True,
        "no_pagefile_settings_changed": True,
        "no_hibernation_settings_changed": True,
        "no_recovery_partitions_modified": True,
    }
    return report
