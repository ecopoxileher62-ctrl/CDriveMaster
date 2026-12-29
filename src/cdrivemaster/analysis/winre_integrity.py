from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone

WINRE_GPT_TYPE = "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
WINRE_SCHEMA = "cdrivemaster.winre-integrity-report.v1"


def parse_reagentc_info(raw: str) -> dict:
    """Parse common reagentc output labels; unknown locale remains UNKNOWN."""
    text = raw or ""
    status = None
    location = None
    for line in text.splitlines():
        stripped = line.strip()
        low = stripped.casefold()
        if re.search(r"windows\s*re\s*status|windows\s*re\s*状态|windows\s*re\s*状态", low):
            value = stripped.split(":", 1)[-1].strip()
            if re.search(r"\benabled\b|已启用|启用", value, re.I):
                status = "ENABLED"
            elif re.search(r"\bdisabled\b|已禁用|禁用", value, re.I):
                status = "DISABLED"
        if re.search(r"windows\s*re\s*location|windows\s*re\s*位置", low):
            location = stripped.split(":", 1)[-1].strip() or None
    return {
        "status": status or "UNKNOWN",
        "location": location,
        "parsed": status is not None,
        "raw_output": text[-12000:],
    }


def assess_winre_integrity(
    reagentc: dict,
    partitions: list[dict],
    image_probe: dict | None = None,
) -> dict:
    """Read-only conservative health classification; never recommends deleting partitions."""
    recovery = []
    for item in partitions or []:
        gpt = str(item.get("gpt_type") or "").strip("{}").lower()
        ptype = str(item.get("type") or "").casefold()
        if gpt == WINRE_GPT_TYPE or ptype == "recovery":
            recovery.append(item)

    enabled = reagentc.get("status") == "ENABLED"
    disabled = reagentc.get("status") == "DISABLED"
    location = reagentc.get("location")
    image_status = (image_probe or {}).get("status", "NOT_CHECKED")
    if enabled and image_status == "FOUND":
        health = "HEALTHY"
        notice = "WinRE 已启用，配置指向的恢复映像可读取；仍不得删除恢复分区或映像。"
    elif enabled and image_status in {"MISSING", "INACCESSIBLE"}:
        health = "ATTENTION"
        notice = "WinRE 显示已启用，但映像缺失或无法读取；不要清理或修改恢复分区，应先由 Windows 恢复工具诊断。"
    elif disabled:
        health = "DISABLED"
        notice = "WinRE 当前禁用；这不代表恢复分区可删除。请先确认用户是否有意禁用及恢复介质是否可用。"
    else:
        health = "UNKNOWN"
        notice = "无法可靠确认 WinRE 状态或映像位置；保持所有恢复分区和映像不变。"

    return {
        "schema": WINRE_SCHEMA,
        "status": "SUCCEEDED",
        "health": health,
        "winre_status": reagentc.get("status", "UNKNOWN"),
        "winre_location": location,
        "image_probe": image_probe or {"status": "NOT_CHECKED"},
        "recovery_partitions": recovery,
        "recovery_partition_count": len(recovery),
        "read_only": True,
        "changes_made": False,
        "delete_recovery_partition_allowed": False,
        "notice": notice,
    }


def inspect_winre_integrity(*, runner=subprocess.run, timeout: int = 60, is_windows: bool | None = None) -> dict:
    """Collect reagentc and GPT recovery partition facts without changing Windows."""
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    if not windows:
        return {
            "schema": WINRE_SCHEMA, "health": "UNSUPPORTED_PLATFORM",
            "read_only": True, "changes_made": False,
            "notice": "WinRE 完整性检查仅支持 Windows。",
        }
    powershell = shutil.which("powershell.exe") or "powershell.exe"
    reagentc_exe = shutil.which("reagentc.exe") or "reagentc.exe"
    try:
        reagent = runner(
            [reagentc_exe, "/info"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            check=False, shell=False,
        )
        reagent_data = parse_reagentc_info((reagent.stdout or "") + "\n" + (reagent.stderr or ""))
        if reagent.returncode != 0:
            reagent_data["status"] = "UNKNOWN"
            reagent_data["command_error"] = (reagent.stderr or reagent.stdout or "")[-3000:]

        ps = r"""
$ErrorActionPreference='Stop'
$parts=@(Get-Partition | ForEach-Object {
  $vol=$null
  try { $vol=Get-Volume -Partition $_ -ErrorAction Stop } catch {}
  [pscustomobject]@{
    DiskNumber=[int]$_.DiskNumber
    PartitionNumber=[int]$_.PartitionNumber
    DriveLetter=[string]$_.DriveLetter
    Type=[string]$_.Type
    GptType=[string]$_.GptType
    Size=[uint64]$_.Size
    IsHidden=[bool]$_.IsHidden
    IsReadOnly=[bool]$_.IsReadOnly
    FileSystem=if($vol){[string]$vol.FileSystem}else{$null}
    FileSystemLabel=if($vol){[string]$vol.FileSystemLabel}else{$null}
  }
})
$parts | ConvertTo-Json -Depth 4 -Compress
"""
        cp = runner(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False,
        )
        if cp.returncode != 0:
            return {
                "schema": WINRE_SCHEMA, "status": "FAILED", "health": "UNKNOWN",
                "reagentc": reagent_data, "partition_status": "QUERY_FAILED",
                "read_only": True, "changes_made": False,
                "notice": "无法读取分区信息；不推断恢复分区状态，也不执行任何修改。",
                "error": (cp.stderr or cp.stdout or "")[-3000:],
            }
        raw_parts = json.loads(cp.stdout or "[]")
        if isinstance(raw_parts, dict):
            raw_parts = [raw_parts]
        if not isinstance(raw_parts, list):
            raise ValueError("分区信息格式异常")
        partitions = [{
            "disk_number": x.get("DiskNumber"),
            "partition_number": x.get("PartitionNumber"),
            "drive_letter": x.get("DriveLetter") or None,
            "type": x.get("Type"),
            "gpt_type": x.get("GptType"),
            "size_bytes": int(x.get("Size") or 0),
            "is_hidden": bool(x.get("IsHidden")),
            "is_read_only": bool(x.get("IsReadOnly")),
            "filesystem": x.get("FileSystem"),
            "filesystem_label": x.get("FileSystemLabel"),
        } for x in raw_parts if isinstance(x, dict)]
        image_probe = {"status": "NOT_CHECKED"}
        location = reagent_data.get("location")
        # Only probe a path if reagentc gave a concrete Windows volume/path.
        match = re.search(
            r"GLOBALROOT\\+device\\+harddisk(\\d+)\\+partition(\\d+)(?:\\+(.*))?$",
            location or "", re.I
        )
        if match:
            disk_no, part_no, relative = int(match.group(1)), int(match.group(2)), match.group(3)
            part = next((x for x in partitions
                         if x["disk_number"] == disk_no and x["partition_number"] == part_no), None)
            if part and relative:
                # Reagentc path is device-based; probe the corresponding partition through a
                # temporary PowerShell volume path lookup, never mount or assign a drive letter.
                probe_script = (
                    "$ErrorActionPreference='Stop'; "
                    f"$p=Get-Partition -DiskNumber {disk_no} -PartitionNumber {part_no}; "
                    "$v=Get-Volume -Partition $p -ErrorAction Stop; "
                    "if(-not $v.Path){throw 'Partition volume path unavailable'}; "
                    f"$f=Join-Path $v.Path '{relative.replace(chr(39), chr(39)*2)}'; "
                    "if(Test-Path -LiteralPath $f -PathType Leaf){"
                    "$i=Get-Item -LiteralPath $f -Force; "
                    "[pscustomobject]@{Status='FOUND';Length=[uint64]$i.Length;Path=$f}|ConvertTo-Json -Compress"
                    "}else{[pscustomobject]@{Status='MISSING';Path=$f}|ConvertTo-Json -Compress}"
                )
                probe = runner(
                    [powershell, "-NoProfile", "-NonInteractive", "-Command", probe_script],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout, check=False, shell=False,
                )
                if probe.returncode == 0:
                    data = json.loads(probe.stdout or "{}")
                    image_probe = {
                        "status": data.get("Status", "UNKNOWN"),
                        "length_bytes": int(data.get("Length") or 0),
                        "path": data.get("Path"),
                    }
                else:
                    image_probe = {"status": "INACCESSIBLE",
                                   "error": (probe.stderr or probe.stdout or "")[-2000:]}
        assessment = assess_winre_integrity(reagent_data, partitions, image_probe)
        assessment["reagentc"] = reagent_data
        assessment["partition_status"] = "SUCCEEDED"
        assessment["all_partitions"] = partitions
        return assessment
    except (subprocess.TimeoutExpired, json.JSONDecodeError, ValueError, TypeError, OSError) as exc:
        return {
            "schema": WINRE_SCHEMA, "health": "UNKNOWN",
            "read_only": True, "changes_made": False,
            "error": repr(exc),
            "notice": "WinRE 检查未能完整完成；恢复分区和映像均保持不变。",
        }
