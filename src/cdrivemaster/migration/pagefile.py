from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid

from cdrivemaster.system_change_journal import persist_system_change_record
from datetime import datetime, timezone
from pathlib import PureWindowsPath

CONFIRM_TOKEN = "MOVE-PAGEFILE"
PLAN_SCHEMA = "cdrivemaster.pagefile-migration-plan.v1"
RESULT_SCHEMA = "cdrivemaster.pagefile-migration-result.v1"


def inspect_pagefile_destination(drive: str, *, runner=subprocess.run) -> dict:
    """Read-only inspect a local fixed NTFS destination volume."""
    drive = drive.strip().rstrip("\\/")
    if len(drive) == 1:
        drive += ":"
    if len(drive) != 2 or drive[1] != ":" or not drive[0].isalpha():
        raise ValueError("目标磁盘请填写盘符，例如 D:")
    powershell = shutil.which("powershell.exe") or "powershell.exe"
    script = (
        "$ErrorActionPreference='Stop'; "
        f'$v=Get-CimInstance Win32_LogicalDisk -Filter "DeviceID=\'{drive}\'"; ' 
        "if($null -eq $v){throw 'Volume not found'}; "
        "[pscustomobject]@{DeviceID=$v.DeviceID;DriveType=$v.DriveType;"
        "FileSystem=$v.FileSystem;FreeSpace=[uint64]$v.FreeSpace;"
        "Size=[uint64]$v.Size;VolumeName=$v.VolumeName;VolumeSerialNumber=$v.VolumeSerialNumber}|ConvertTo-Json -Compress"
    )
    cp=runner([powershell,"-NoProfile","-NonInteractive","-Command",script],
              capture_output=True,text=True,encoding="utf-8",errors="replace",
              timeout=30,check=False,shell=False)
    if cp.returncode != 0:
        raise OSError((cp.stderr or cp.stdout or "无法读取目标磁盘信息")[-2000:])
    data=json.loads(cp.stdout or "{}")
    if not isinstance(data,dict):
        raise ValueError("目标磁盘信息格式异常")
    return {
        "drive":str(data.get("DeviceID",drive)),
        "drive_type":int(data.get("DriveType") or 0),
        "filesystem":str(data.get("FileSystem") or ""),
        "free_bytes":int(data.get("FreeSpace") or 0),
        "size_bytes":int(data.get("Size") or 0),
        "volume_name":str(data.get("VolumeName") or ""),
        "volume_serial_number":str(data.get("VolumeSerialNumber") or "").strip().upper(),
        "read_only":True,
    }


def build_pagefile_migration_plan(
    *,
    destination: dict,
    target_max_mb: int,
    target_initial_mb: int | None = None,
    system_drive: str = "C:",
    current_pagefiles: list[dict] | None = None,
    keep_system_drive_pagefile_mb: int = 1024,
    reserve_bytes: int = 5 * 1024**3,
    crash_dump_mode: str = "UNKNOWN",
    is_windows: bool | None = None,
) -> dict:
    windows=os.name=="nt" if is_windows is None else bool(is_windows)
    drive=str(destination.get("drive","")).upper().rstrip("\\/")
    if len(drive)==1: drive += ":"
    if len(drive)!=2 or drive[1]!=":" or not drive[0].isalpha():
        raise ValueError("目标磁盘盘符无效")
    if drive == system_drive.upper().rstrip("\\/"):
        raise ValueError("目标磁盘不能与系统盘相同")
    if destination.get("drive_type") != 3:
        raise ValueError("目标必须是本机固定磁盘，不能使用网络盘或可移动盘")
    if str(destination.get("filesystem","")).upper() != "NTFS":
        raise ValueError("目标磁盘必须使用 NTFS 文件系统")
    volume_serial = str(destination.get("volume_serial_number") or "").strip().upper()
    if not volume_serial:
        raise ValueError("无法读取目标磁盘卷序列号；请重新扫描或更换目标磁盘")
    if not isinstance(target_max_mb,int) or target_max_mb < 1024 or target_max_mb > 131072:
        raise ValueError("分页文件最大值必须在 1024–131072 MB 范围内")
    initial=target_initial_mb if target_initial_mb is not None else min(target_max_mb,4096)
    if not isinstance(initial,int) or initial < 512 or initial > target_max_mb:
        raise ValueError("初始大小必须在 512 MB 至最大值之间")
    keep=int(keep_system_drive_pagefile_mb)
    if keep < 0 or keep > 16384:
        raise ValueError("系统盘保留分页文件大小无效")
    required=(target_max_mb+keep)*1024**2+reserve_bytes
    free=int(destination.get("free_bytes") or 0)
    if free < required:
        raise ValueError("目标磁盘空间不足：需要预留分页文件空间及至少 5 GiB 安全余量")
    if crash_dump_mode.upper() in {"COMPLETE","AUTOMATIC","KERNEL"} and keep < 1024:
        raise ValueError("当前崩溃转储模式要求保留系统盘分页文件；至少保留 1024 MB，或先由用户调整转储策略")
    if not windows:
        raise OSError("分页文件迁移仅支持 Windows")
    return {
        "schema":PLAN_SCHEMA,
        "created_at":datetime.now(timezone.utc).isoformat(),
        "supported":True,
        "read_only":True,
        "execution_enabled":True,
        "requires_administrator":True,
        "requires_explicit_confirmation":CONFIRM_TOKEN,
        "destination_drive":drive,
        "destination_volume_serial_number":volume_serial,
        "target_initial_mb":initial,
        "target_max_mb":target_max_mb,
        "keep_system_drive_pagefile_mb":keep,
        "system_drive":system_drive.upper().rstrip("\\/"),
        "destination_free_bytes":free,
        "required_free_bytes":required,
        "crash_dump_mode":crash_dump_mode,
        "current_pagefiles":current_pagefiles or [],
        "reboot_required":True,
        "impact":[
            "Windows 将在重启后应用新的分页文件配置。",
            "建议保留系统盘小型分页文件以兼容崩溃转储。",
            "迁移期间不得删除或手动移动 pagefile.sys。",
            "如果目标磁盘不可用，系统可能无法按预期获得分页空间。",
        ],
        "notice":"本计划只做预检。必须在执行前保存原配置，并在重启后复核实际分页文件位置。",
    }


def execute_pagefile_migration(
    plan:dict, *, confirmation:str="", runner=subprocess.run,
    admin_check=None, timeout:int=90, destination_inspector=None,
    current_system_drive: str | None = None
)->dict:
    if plan.get("schema")!=PLAN_SCHEMA or plan.get("supported") is not True:
        raise ValueError("分页文件迁移计划无效")
    if confirmation!=CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if os.name!="nt":
        raise OSError("分页文件迁移仅支持 Windows")
    if admin_check is None:
        import ctypes
        try: admin_check=lambda:bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception: admin_check=lambda:False
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")

    dest=str(plan.get("destination_drive","")).upper().rstrip("\\\\/")
    sysdrive=str(plan.get("system_drive","")).upper().rstrip("\\\\/")
    if len(dest)!=2 or dest[1] != ":" or not dest[0].isalpha():
        raise ValueError("迁移计划目标盘符无效")
    if len(sysdrive)!=2 or sysdrive[1] != ":" or not sysdrive[0].isalpha() or dest==sysdrive:
        raise ValueError("迁移计划系统盘或目标盘无效")
    if current_system_drive is None:
        system_root=PureWindowsPath(os.environ.get("SystemRoot",""))
        if not system_root.is_absolute() or len(system_root.drive)!=2 or system_root.drive[1] != ":":
            raise OSError("无法确认当前 Windows 系统卷；未更改分页文件配置")
        current_system_drive=system_root.drive.upper()
    else:
        current_system_drive=str(current_system_drive).upper().rstrip("\\\\/")
    if current_system_drive != sysdrive:
        raise ValueError("迁移计划系统盘与当前 Windows 系统卷不一致；请重新扫描")
    initial=plan.get("target_initial_mb"); maximum=plan.get("target_max_mb")
    keep=plan.get("keep_system_drive_pagefile_mb")
    if any(type(x) is not int for x in (initial,maximum,keep)) or not (512 <= initial <= maximum <= 131072) or not (0 <= keep <= 16384):
        raise ValueError("迁移计划中的分页文件大小参数无效")
    reserve=int(plan.get("required_free_bytes",0))-((maximum+keep)*1024**2)
    if reserve < 5*1024**3:
        raise ValueError("迁移计划缺少至少 5 GiB 安全余量")
    expected_serial=str(plan.get("destination_volume_serial_number") or "").strip().upper()
    if not expected_serial:
        raise ValueError("迁移计划缺少目标卷序列号；请重新生成计划")
    inspector=destination_inspector or inspect_pagefile_destination
    fresh=inspector(dest, runner=runner) if destination_inspector is None else inspector(dest)
    if (str(fresh.get("drive","")).upper().rstrip("\\\\/") != dest
            or fresh.get("drive_type") != 3
            or str(fresh.get("filesystem","")).upper() != "NTFS"
            or str(fresh.get("volume_serial_number") or "").strip().upper() != expected_serial):
        raise ValueError("执行前复核失败：目标卷身份、固定磁盘类型或 NTFS 文件系统已变化")
    fresh_free=fresh.get("free_bytes")
    required=(maximum+keep)*1024**2+reserve
    if type(fresh_free) is not int or fresh_free < required:
        raise ValueError("执行前复核发现目标磁盘空间不足；未更改分页文件配置")
    sysdrive=plan["system_drive"]
    initial=int(plan["target_initial_mb"])
    maximum=int(plan["target_max_mb"])
    keep=int(plan["keep_system_drive_pagefile_mb"])
    # Persist a recovery snapshot to the current user's profile BEFORE changing WMI.
    # If the snapshot cannot be written, the PowerShell script exits without mutation.
    snapshot_dir = os.path.join(
        os.path.expanduser("~"), ".cdrivemaster", "system-change-snapshots"
    )
    os.makedirs(snapshot_dir, exist_ok=True)
    snapshot_path = os.path.join(
        snapshot_dir,
        f"pagefile-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}.json",
    )
    journal_before = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "system_drive": sysdrive,
        "destination_drive": dest,
        "target_initial_mb": initial,
        "target_max_mb": maximum,
        "keep_system_drive_pagefile_mb": keep,
        "prechange_snapshot_path": snapshot_path,
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="PAGEFILE_MIGRATION",
        phase="PREPARED",
        status="PENDING",
        before=journal_before,
        details={"prechange_snapshot_required": True, "reboot_verification_required": True},
    )
    if journal.get("persisted") is not True or not journal.get("record_id"):
        raise OSError("分页文件变更前日志未成功保存；未执行 WMI 修改")
    env=os.environ.copy()
    env.update({
        "CDM_KEEP_MB":str(keep),"CDM_SYS_DRIVE":sysdrive,
        "CDM_DEST_DRIVE":dest,"CDM_INITIAL_MB":str(initial),
        "CDM_MAX_MB":str(maximum),
        "CDM_SNAPSHOT_PATH":snapshot_path,
    })
    script = r"""
$ErrorActionPreference='Stop'
$cs=Get-CimInstance Win32_ComputerSystem
$oldAuto=[bool]$cs.AutomaticManagedPagefile
$oldSettings=@(Get-CimInstance Win32_PageFileSetting | ForEach-Object {
  @{Name=[string]$_.Name;InitialSize=[int]$_.InitialSize;MaximumSize=[int]$_.MaximumSize}
})
$snapshot = [pscustomobject]@{
  Schema='cdrivemaster.pagefile-prechange-snapshot.v1'
  CapturedAtUtc=[DateTime]::UtcNow.ToString('o')
  ComputerName=$env:COMPUTERNAME
  AutomaticManagedPagefile=$oldAuto
  Settings=$oldSettings
  PlannedDestination=$env:CDM_DEST_DRIVE
  PlannedInitialMb=[int]$env:CDM_INITIAL_MB
  PlannedMaximumMb=[int]$env:CDM_MAX_MB
  PlannedSystemKeepMb=[int]$env:CDM_KEEP_MB
}
$snapshotPath=$env:CDM_SNAPSHOT_PATH
$tempSnapshot=$snapshotPath + '.tmp'
$snapshot | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $tempSnapshot -Encoding UTF8
Move-Item -LiteralPath $tempSnapshot -Destination $snapshotPath -Force
if(-not (Test-Path -LiteralPath $snapshotPath -PathType Leaf)){throw 'Pre-change snapshot was not persisted'}
try {
  Set-CimInstance -InputObject $cs -Property @{AutomaticManagedPagefile=$false} | Out-Null
  Get-CimInstance Win32_PageFileSetting | Remove-CimInstance -ErrorAction Stop
  if([int]$env:CDM_KEEP_MB -gt 0) {
    New-CimInstance -ClassName Win32_PageFileSetting -Namespace root/cimv2 -Property @{
      Name=($env:CDM_SYS_DRIVE + '\pagefile.sys')
      InitialSize=[int]$env:CDM_KEEP_MB
      MaximumSize=[int]$env:CDM_KEEP_MB
    } | Out-Null
  }
  New-CimInstance -ClassName Win32_PageFileSetting -Namespace root/cimv2 -Property @{
    Name=($env:CDM_DEST_DRIVE + '\pagefile.sys')
    InitialSize=[int]$env:CDM_INITIAL_MB
    MaximumSize=[int]$env:CDM_MAX_MB
  } | Out-Null
  [pscustomobject]@{Status='CONFIGURED';AutomaticManagedPagefile=$false;
    Settings=@(Get-CimInstance Win32_PageFileSetting | Select-Object Name,InitialSize,MaximumSize)} |
    ConvertTo-Json -Depth 4 -Compress
} catch {
  try {
    Get-CimInstance Win32_PageFileSetting | Remove-CimInstance -ErrorAction SilentlyContinue
    Set-CimInstance -InputObject $cs -Property @{AutomaticManagedPagefile=$oldAuto} | Out-Null
    foreach($x in $oldSettings) {
      New-CimInstance -ClassName Win32_PageFileSetting -Namespace root/cimv2 -Property @{
        Name=$x.Name;InitialSize=$x.InitialSize;MaximumSize=$x.MaximumSize
      } | Out-Null
    }
  } catch { Write-Error ("Rollback failed: " + $_.Exception.Message) }
  throw
}
"""
    powershell=shutil.which("powershell.exe") or "powershell.exe"
    try:
        cp=runner([powershell,"-NoProfile","-NonInteractive","-Command",script],
                  capture_output=True,text=True,encoding="utf-8",errors="replace",
                  timeout=timeout,check=False,shell=False,env=env)
        success=cp.returncode==0 and '"Status":"CONFIGURED"' in (cp.stdout or "").replace(" ", "")
        try:
            journal_final = persist_system_change_record(
                operation="PAGEFILE_MIGRATION",
                phase="AWAITING_REBOOT" if success else "NEEDS_REVIEW",
                status="CONFIGURED_REBOOT_REQUIRED" if success else "FAILED",
                before=journal_before,
                after={
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                    "exit_code": int(cp.returncode),
                    "prechange_snapshot_persisted": os.path.isfile(snapshot_path),
                    "stdout": (cp.stdout or "")[-3000:],
                    "stderr": (cp.stderr or "")[-2000:],
                },
                details={"record_id": journal["record_id"]},
                record_id=journal["record_id"],
            )
            final_journal_persisted = journal_final.get("persisted") is True
            final_journal_path = journal_final.get("journal_path") or journal.get("journal_path")
            final_journal_error = None if final_journal_persisted else "最终状态日志未保存"
        except OSError as exc:
            # WMI has already run. Preserve the command outcome; do not report a false launch failure.
            final_journal_persisted = False
            final_journal_path = journal.get("journal_path")
            final_journal_error = repr(exc)
        return {
            "schema":RESULT_SCHEMA,
            "journal_path": final_journal_path,
            "journal_persisted": final_journal_persisted,
            "journal_error": final_journal_error,
            "status":"CONFIGURED_REBOOT_REQUIRED" if success else "FAILED",
            "exit_code":cp.returncode,
            "stdout":(cp.stdout or "")[-6000:],
            "stderr":(cp.stderr or "")[-4000:],
            "reboot_required":success,
            "system_drive_pagefile_retained_mb":keep,
            "destination_drive":dest,
            "rollback_attempted_on_error":not success,
            "prechange_snapshot_path":snapshot_path,
            "prechange_snapshot_persisted":os.path.isfile(snapshot_path),
            "notice":("配置已写入 Windows；变更前配置快照已单独保存。请保存工作并重启，重启后必须重新扫描验证实际 pagefile.sys 位置和大小。"
                      if success else "配置失败。变更前快照已保存；脚本同时尝试恢复原自动管理策略和分页文件设置。重启前请复核当前分页文件配置。"),
            "shell":False,
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="PAGEFILE_MIGRATION", phase="INTERRUPTED", status="TIMEOUT",
            before=journal_before,
            details={"record_id": journal["record_id"], "error": repr(exc),
                     "prechange_snapshot_persisted": os.path.isfile(snapshot_path)},
            record_id=journal["record_id"],
        )
        return {"schema":RESULT_SCHEMA,"status":"TIMEOUT",
                "journal_path": journal_final["journal_path"],
                "journal_persisted": journal_final["persisted"],"error":repr(exc),
                "reboot_required":False,"prechange_snapshot_path":snapshot_path,
                "prechange_snapshot_persisted":os.path.isfile(snapshot_path),
                "notice":"命令超时；变更前快照路径已记录。不要重复执行，请先重新读取 Windows 分页文件配置并检查是否已部分变更。"}


VERIFY_SCHEMA = "cdrivemaster.pagefile-migration-verification.v1"


def evaluate_pagefile_migration_state(
    plan: dict,
    *,
    automatic_managed: bool | None,
    settings: list[dict],
    usage: list[dict],
) -> dict:
    """Compare post-reboot WMI configuration and active pagefiles against a saved plan."""
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("分页文件迁移计划无效")
    destination = str(plan["destination_drive"]).upper().rstrip("\\/")
    system_drive = str(plan["system_drive"]).upper().rstrip("\\/")
    expected_keep = int(plan["keep_system_drive_pagefile_mb"])
    expected_initial = int(plan["target_initial_mb"])
    expected_max = int(plan["target_max_mb"])

    def norm(value: str) -> str:
        return str(value or "").replace("/", "\\").strip().rstrip("\\").casefold()

    setting_by_name = {norm(x.get("name")): x for x in settings}
    usage_by_name = {norm(x.get("name")): x for x in usage}
    dest_name = norm(destination + "\\pagefile.sys")
    sys_name = norm(system_drive + "\\pagefile.sys")
    dest_setting = setting_by_name.get(dest_name)
    sys_setting = setting_by_name.get(sys_name)
    dest_active = usage_by_name.get(dest_name)
    sys_active = usage_by_name.get(sys_name)

    checks = {
        "automatic_management_disabled": automatic_managed is False,
        "destination_setting_present": dest_setting is not None,
        "destination_pagefile_active": dest_active is not None,
        "destination_size_matches": bool(
            dest_setting
            and int(dest_setting.get("initial_size_mb") or -1) == expected_initial
            and int(dest_setting.get("maximum_size_mb") or -1) == expected_max
        ),
        "system_pagefile_retained": (
            sys_setting is not None and sys_active is not None
            if expected_keep > 0 else sys_setting is None and sys_active is None
        ),
        "system_pagefile_size_matches": (
            bool(sys_setting
                 and int(sys_setting.get("initial_size_mb") or -1) == expected_keep
                 and int(sys_setting.get("maximum_size_mb") or -1) == expected_keep)
            if expected_keep > 0 else sys_setting is None
        ),
    }
    passed = all(checks.values())
    return {
        "schema": VERIFY_SCHEMA,
        "status": "VERIFIED" if passed else "MISMATCH",
        "verified": passed,
        "checks": checks,
        "automatic_managed": automatic_managed,
        "settings": settings,
        "active_pagefiles": usage,
        "destination_drive": destination,
        "system_drive": system_drive,
        "notice": (
            "重启后分页文件配置与活动状态均符合迁移计划。仍建议观察系统稳定性及提交限制。"
            if passed else
            "重启后分页文件状态与计划不完全一致。不要再次执行迁移；检查磁盘是否可用、Windows 实际分页文件及崩溃转储配置。"
        ),
        "read_only": True,
        "changes_made": False,
    }


def verify_pagefile_migration_after_reboot(
    plan: dict,
    *,
    runner=subprocess.run,
    timeout: int = 45,
) -> dict:
    """Read-only post-reboot verification using live WMI state."""
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("分页文件迁移计划无效")
    if os.name != "nt":
        raise OSError("重启后分页文件验证仅支持 Windows")
    powershell = shutil.which("powershell.exe") or "powershell.exe"
    script = r"""
$ErrorActionPreference='Stop'
$cs=Get-CimInstance Win32_ComputerSystem
$settings=@(Get-CimInstance Win32_PageFileSetting | ForEach-Object {
  @{Name=[string]$_.Name;InitialSize=[int]$_.InitialSize;MaximumSize=[int]$_.MaximumSize}
})
$usage=@(Get-CimInstance Win32_PageFileUsage | ForEach-Object {
  @{Name=[string]$_.Name;AllocatedBaseSize=[int]$_.AllocatedBaseSize;
    CurrentUsage=[int]$_.CurrentUsage;PeakUsage=[int]$_.PeakUsage}
})
[pscustomobject]@{
  AutomaticManagedPagefile=[bool]$cs.AutomaticManagedPagefile
  Settings=$settings
  Usage=$usage
} | ConvertTo-Json -Depth 5 -Compress
"""
    try:
        cp = runner(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False,
        )
        if cp.returncode != 0:
            return {
                "schema": VERIFY_SCHEMA, "status": "QUERY_FAILED",
                "verified": False, "read_only": True, "changes_made": False,
                "stderr": (cp.stderr or cp.stdout or "")[-4000:],
                "notice": "无法读取重启后的分页文件状态；未作任何修改。",
            }
        data = json.loads(cp.stdout or "{}")
        if not isinstance(data, dict):
            raise ValueError("分页文件验证数据格式异常")
        settings = data.get("Settings") or []
        usage = data.get("Usage") or []
        if isinstance(settings, dict):
            settings = [settings]
        if isinstance(usage, dict):
            usage = [usage]
        normalized_settings = [{
            "name": str(x.get("Name", "")),
            "initial_size_mb": _safe_int(x.get("InitialSize")),
            "maximum_size_mb": _safe_int(x.get("MaximumSize")),
        } for x in settings if isinstance(x, dict)]
        normalized_usage = [{
            "name": str(x.get("Name", "")),
            "allocated_base_size_mb": _safe_int(x.get("AllocatedBaseSize")),
            "current_usage_mb": _safe_int(x.get("CurrentUsage")),
            "peak_usage_mb": _safe_int(x.get("PeakUsage")),
        } for x in usage if isinstance(x, dict)]
        return evaluate_pagefile_migration_state(
            plan,
            automatic_managed=data.get("AutomaticManagedPagefile"),
            settings=normalized_settings,
            usage=normalized_usage,
        )
    except (subprocess.TimeoutExpired, json.JSONDecodeError, ValueError, TypeError) as exc:
        return {
            "schema": VERIFY_SCHEMA, "status": "QUERY_FAILED",
            "verified": False, "read_only": True, "changes_made": False,
            "error": repr(exc),
            "notice": "验证过程超时或数据异常；未作任何修改，请重新扫描后再判断。",
        }


def _safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
