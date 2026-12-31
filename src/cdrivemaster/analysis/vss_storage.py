"""Read-only inspection of Volume Shadow Copy storage and its protection rules.

The module parses the output of ``vssadmin list shadowstorage`` and cross
references the partition table so that Windows recovery environment (WinRE)
and OEM recovery partitions are never presented as reclaimable space.

Nothing here changes quota, deletes shadow copies or touches recovery
partitions.  It only reports what Windows says and states the official
constraints that apply to any manual change.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import datetime, timezone

SCHEMA = "cdrivemaster.vss-storage-inspection.v1"

_SIZE_PATTERN = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(字节|bytes|B|KB|MB|GB|TB)")
_PERCENT_PATTERN = re.compile(r"\(([0-9]+(?:\.[0-9]+)?)%\)")
_DRIVE_PATTERN = re.compile(r"\(([A-Za-z]):\)")
# The English output starts the block with "For volume: (C:)" while the Chinese
# output uses "卷: (C:)", so both wordings must be recognised or the volume
# list stays empty on an English Windows installation.
_VOLUME_HEADER = re.compile(r"^\s*(?:For\s+)?(卷|Volume)\s*:", re.IGNORECASE)
_USED = re.compile(r"(已用卷影副本存储空间|Used\s+Shadow\s+Copy\s+Storage\s+space)", re.IGNORECASE)
_ALLOCATED = re.compile(r"(分配\s*的?卷影副本存储空间|Allocated\s+Shadow\s+Copy\s+Storage\s+space)", re.IGNORECASE)
_MAXIMUM = re.compile(r"(最大卷影副本存储空间|Maximum\s+Shadow\s+Copy\s+Storage\s+space)", re.IGNORECASE)

_MULTIPLIERS = {
    "字节": 1, "bytes": 1, "B": 1,
    "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4,
}


def _to_bytes(value: str, unit: str) -> int:
    multiplier = _MULTIPLIERS.get(unit, 1)
    try:
        return int(float(value) * multiplier)
    except (TypeError, ValueError):
        return 0


def _parse_size(line: str) -> tuple[int | None, float | None]:
    match = _SIZE_PATTERN.search(line)
    if not match:
        return None, None
    size = _to_bytes(match.group(1), match.group(2))
    percent_match = _PERCENT_PATTERN.search(line)
    percent = float(percent_match.group(1)) if percent_match else None
    return size, percent


def parse_shadowstorage_output(text: str) -> list[dict]:
    """Parse ``vssadmin list shadowstorage`` output into per-volume records."""
    volumes: list[dict] = []
    current: dict | None = None
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _VOLUME_HEADER.match(line):
            drive_match = _DRIVE_PATTERN.search(line)
            current = {
                "drive": f"{drive_match.group(1).upper()}:" if drive_match else None,
                "used_bytes": None,
                "used_percent": None,
                "allocated_bytes": None,
                "allocated_percent": None,
                "maximum_bytes": None,
                "maximum_percent": None,
            }
            volumes.append(current)
            continue
        if current is None:
            continue
        if _USED.search(line):
            current["used_bytes"], current["used_percent"] = _parse_size(line)
        elif _ALLOCATED.search(line):
            current["allocated_bytes"], current["allocated_percent"] = _parse_size(line)
        elif _MAXIMUM.search(line):
            current["maximum_bytes"], current["maximum_percent"] = _parse_size(line)
    return volumes


def _list_recovery_partitions(runner=subprocess.run, timeout: int = 60) -> list[dict]:
    powershell = shutil.which("powershell.exe") or "powershell.exe"
    script = (
        "Get-Partition -ErrorAction SilentlyContinue | "
        "Select-Object DiskNumber,PartitionNumber,DriveLetter,Type,GptType,MbrType,Size,IsHidden,IsSystem,IsBoot,NoDefaultDriveLetter | ConvertTo-Json -Compress"
    )
    try:
        proc = runner(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False, shell=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise OSError("无法读取 Windows 分区表") from exc
    if proc.returncode != 0:
        raise OSError((proc.stderr or proc.stdout or "分区表查询失败")[-1200:])
    import json

    try:
        payload = json.loads((proc.stdout or "").strip() or "null")
    except json.JSONDecodeError as exc:
        raise ValueError("分区表响应不是有效 JSON") from exc
    if payload is None:
        raise ValueError("分区表查询没有返回可验证的数据")
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise ValueError("分区表响应格式异常")
    partitions = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        drive_letter = str(item.get("DriveLetter") or "").strip()
        partition_type = str(item.get("Type") or "")
        gpt_type = str(item.get("GptType") or "").strip().casefold()
        mbr_type = str(item.get("MbrType") or "").strip().casefold()
        hidden = bool(item.get("IsHidden"))
        system = bool(item.get("IsSystem"))
        boot = bool(item.get("IsBoot"))
        no_default_letter = bool(item.get("NoDefaultDriveLetter"))
        recovery_guid = "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
        recovery = (
            "recovery" in partition_type.casefold()
            or gpt_type.strip("{}") == recovery_guid
            or mbr_type in {"0x27", "39"}
        )
        protected = (
            recovery or "reserved" in partition_type.casefold()
            or hidden or system or boot or no_default_letter
            or not drive_letter
        )
        reasons = []
        if recovery:
            reasons.append("Windows Recovery partition type")
        if "reserved" in partition_type.casefold():
            reasons.append("reserved partition")
        if hidden:
            reasons.append("hidden partition")
        if system:
            reasons.append("system partition")
        if boot:
            reasons.append("boot partition")
        if no_default_letter or not drive_letter:
            reasons.append("no default drive letter")
        partitions.append({
            "disk_number": item.get("DiskNumber"),
            "partition_number": item.get("PartitionNumber"),
            "drive_letter": drive_letter or None,
            "type": partition_type,
            "gpt_type": gpt_type or None,
            "mbr_type": mbr_type or None,
            "size_bytes": item.get("Size"),
            "is_hidden": hidden,
            "is_system": system,
            "is_boot": boot,
            "no_default_drive_letter": no_default_letter,
            "recovery_partition": recovery,
            "protected": protected,
            "protection_reasons": reasons,
        })
    return partitions


def inspect_vss_storage(
    *,
    runner=subprocess.run,
    is_windows: bool | None = None,
    timeout: int = 60,
) -> dict:
    """Report shadow copy storage per volume without changing any setting."""
    windows = os.name == "nt" if is_windows is None else bool(is_windows)
    if not windows:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": False,
            "volumes": [],
            "notice": "仅支持 Windows；未读取任何卷影副本存储信息。",
        }

    vssadmin = shutil.which("vssadmin.exe") or "vssadmin.exe"
    try:
        proc = runner(
            [vssadmin, "list", "shadowstorage"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False, shell=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": True,
            "status": "TIMEOUT",
            "volumes": [],
            "notice": "读取卷影副本存储超时；请在系统保护界面人工确认。",
        }
    except OSError as exc:
        return {
            "schema": SCHEMA,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "supported": True,
            "status": "FAILED",
            "volumes": [],
            "error": repr(exc),
            "notice": "无法调用 vssadmin 读取卷影副本存储。",
        }

    output = (proc.stdout or "") + (proc.stderr or "")
    volumes = parse_shadowstorage_output(output)
    try:
        partitions = _list_recovery_partitions(runner=runner, timeout=timeout)
        partition_inventory_status = "VERIFIED"
        partition_inventory_error = None
    except (OSError, ValueError) as exc:
        partitions = []
        partition_inventory_status = "UNKNOWN"
        partition_inventory_error = repr(exc)
    protected_partitions = [item for item in partitions if item.get("protected")]
    recovery_partitions = [item for item in protected_partitions if item.get("recovery_partition")]
    protected_drives = set()
    for item in recovery_partitions:
        letter = str(item.get("drive_letter") or "").strip().rstrip(":").upper()
        if letter:
            protected_drives.add(f"{letter}:")

    for volume in volumes:
        drive = volume.get("drive")
        is_protected = bool(drive and drive in protected_drives)
        volume["recovery_partition"] = is_protected
        # Fail closed: if partition inventory failed, never label used VSS space
        # reclaimable. The tool does not delete partitions, but the UI must not
        # imply a safe cleanup opportunity without verified recovery metadata.
        volume["protection_status"] = "VERIFIED" if partition_inventory_status == "VERIFIED" else "UNKNOWN"
        volume["protected"] = is_protected or partition_inventory_status != "VERIFIED"
        volume["reclaimable"] = not volume["protected"]

    used_total = sum(int(item.get("used_bytes") or 0) for item in volumes)
    max_total = sum(int(item.get("maximum_bytes") or 0) for item in volumes)
    reclaimable = [
        item for item in volumes
        if not item.get("protected") and int(item.get("used_bytes") or 0) > 0
    ]
    return {
        "schema": SCHEMA,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "supported": True,
        "status": "OK" if proc.returncode == 0 else "PARTIAL",
        "exit_code": int(proc.returncode),
        "volumes": volumes,
        "totals": {
            "used_bytes": used_total,
            "maximum_bytes": max_total,
        },
        "recovery_protection": {
            "inventory_status": partition_inventory_status,
            "inventory_error": partition_inventory_error,
            "recovery_partitions": recovery_partitions,
            "protected_partitions": protected_partitions,
            "protected_drives": sorted(protected_drives),
            "policy": (
                "WinRE / OEM 恢复分区不参与卷影副本清理，任何情况下都不得删除或调整其配额。"
            ),
        },
        "retention_policy": {
            "action": (
                "建议通过系统保护界面删除旧版本以释放已占用空间"
                if reclaimable else
                "当前没有可回收的卷影副本占用，无需清理"
            ),
            "keep": "保留最近的还原点与至少一个系统映像",
            "how": "控制面板 → 系统 → 系统保护 → 配置 → 删除（仅由用户在官方界面执行）",
        },
        "risks": [
            "微软官方说明：调整卷影副本存储空间可能导致已有卷影副本被删除且无法恢复。",
            "删除系统映像前必须确认 WinRE 与 OEM 恢复分区完好，否则系统无法启动。",
            "本工具只读取状态，不删除卷影副本、不调整配额、不触碰恢复分区。",
        ],
        "notice": "卷影副本存储信息为只读采集；任何配额或清理动作都需用户在官方界面执行。",
    }
