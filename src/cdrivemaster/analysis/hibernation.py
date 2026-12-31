from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from .space_measurement import capture_volume_snapshot, compare_volume_snapshots

from cdrivemaster.system_change_journal import persist_system_change_record

CONFIRM_TOKEN = "HIBERNATION-OFF"


def _is_windows() -> bool:
    return os.name == "nt"


def build_hibernation_plan(root: str = "C:/") -> dict:
    """
    Read-only plan for disabling hibernation. It does not change power settings.
    Disabling hibernation removes hiberfil.sys and also disables Windows Hibernate;
    Fast Startup may also be affected depending on Windows configuration.
    """
    path = Path(root) / "hiberfil.sys"
    try:
        st = path.stat()
        exists, size, error = True, int(st.st_size), None
    except FileNotFoundError:
        exists, size, error = False, 0, None
    except OSError as exc:
        exists, size, error = None, None, repr(exc)

    return {
        "schema": "cdrivemaster.hibernation-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "hiberfil": str(path),
        "hiberfil_exists": exists,
        "hiberfil_size_bytes": size,
        "inspection_error": error,
        "estimated_reclaim_bytes": size if exists is True else (0 if exists is False else None),
        "operation": ["powercfg.exe", "/hibernate", "off"],
        "requires_windows": True,
        "requires_administrator": True,
        "requires_explicit_confirmation": CONFIRM_TOKEN,
        "reversible": True,
        "impact": [
            "Windows 休眠功能将被关闭",
            "快速启动可能受到影响，取决于系统配置",
            "重新开启休眠可使用 powercfg /hibernate on；hiberfil.sys 会重新创建并占用空间",
        ],
        "execution_enabled": False,
        "notice": "计划仅为只读评估；释放量以执行后实际 C 盘空闲空间变化为准。",
    }


def _execution_root(root: str | None, plan: dict) -> str:
    # powercfg always changes the running Windows installation, not a chosen disk.
    if os.name == "nt":
        system = PureWindowsPath(os.environ.get("SystemRoot", ""))
        if not system.is_absolute() or len(system.drive) != 2 or system.drive[1] != ":":
            raise OSError("无法确认 Windows 系统卷")
        if root is not None and PureWindowsPath(root) != PureWindowsPath(system.anchor):
            raise ValueError("休眠设置只能针对当前 Windows 系统卷")
        root = system.anchor
    elif root is None:
        raise OSError("无法确认系统卷")
    expected = Path(root) / "hiberfil.sys"
    if not isinstance(plan.get("hiberfil"), str) or Path(plan["hiberfil"]).absolute() != expected.absolute():
        raise ValueError("休眠计划与当前系统卷不一致，请重新生成计划")
    return root


def _file_state(path: Path) -> dict:
    try:
        st = path.stat()
        return {"exists": True, "size_bytes": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
    except FileNotFoundError:
        return {"exists": False, "size_bytes": 0}
    except OSError as exc:
        return {"exists": None, "size_bytes": None, "error": repr(exc)}


def _apply_hibernation(plan, *, root, runner, timeout, args, operation, confirmation, requested):
    root = _execution_root(root, plan)
    hiberfil = Path(root) / "hiberfil.sys"
    before = capture_volume_snapshot(root)
    if before.get("status") != "SUCCEEDED":
        raise OSError("无法读取系统卷空间，未执行休眠设置")
    before_state = {"captured_at": datetime.now(timezone.utc).isoformat(), "root": str(root),
                    "free_bytes": before["free_bytes"], "volume_snapshot": before,
                    "hiberfil": str(hiberfil), "hiberfil_state": _file_state(hiberfil),
                    "plan": plan, **requested}
    details = {"requires_confirmation": confirmation, "reversible": True}
    journal = persist_system_change_record(operation=operation, phase="PREPARED", status="PENDING",
                                           before=before_state, details=details)
    if journal.get("persisted") is not True:
        raise OSError("休眠设置前日志未保存，未执行命令")
    argv = [shutil.which("powercfg.exe") or "powercfg.exe", *args]
    after = {}
    file_after = None
    code, stdout, stderr = None, "", ""
    try:
        cp = runner(argv, capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=timeout, check=False, shell=False)
    except (subprocess.TimeoutExpired, TimeoutError, OSError) as exc:
        status = "TIMEOUT" if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)) else "LAUNCH_FAILED"
        stderr = repr(exc)
    else:
        code, stdout, stderr = int(cp.returncode), cp.stdout or "", cp.stderr or ""
        status = "SUCCEEDED" if code == 0 else "FAILED"
        after = capture_volume_snapshot(root)
        file_after = _file_state(hiberfil)
    measurement = compare_volume_snapshots(before, after)
    delta = measurement["verified_free_space_delta_bytes"]
    after_state = {"captured_at": datetime.now(timezone.utc).isoformat(),
                   "free_bytes": after.get("free_bytes"), "hiberfil_state": file_after,
                   "actual_free_space_delta_bytes": delta, "space_measurement": measurement,
                   "exit_code": code}
    phase = "COMPLETED" if status == "SUCCEEDED" else "INTERRUPTED" if status == "TIMEOUT" else "NEEDS_REVIEW"
    try:
        final = persist_system_change_record(operation=operation, phase=phase, status=status,
            before=before_state, after=after_state,
            details={**details, "stdout": stdout[-2000:], "stderr": stderr[-2000:]},
            record_id=journal["record_id"])
        persisted = final.get("persisted") is True
        journal_error = None if persisted else "最终日志未保存"
    except OSError as exc:
        persisted, journal_error = False, repr(exc)
    notice = ("Windows 已接受命令；请复核休眠文件及电源选项。" if status == "SUCCEEDED" else
              "命令未确认成功；先复核电源设置，不要立即重复执行。")
    if delta is None:
        notice += "实际空间变化未能核实。"
    if not persisted:
        notice += "最终日志未保存，请先检查当前设置。"
    return {"status": status, "created_at": datetime.now(timezone.utc).isoformat(),
            "journal_path": journal["journal_path"], "journal_record_id": journal["record_id"],
            "journal_persisted": persisted, "journal_error": journal_error,
            "exit_code": code, "stdout": stdout[-6000:], "stderr": stderr[-3000:],
            "free_before_bytes": before["free_bytes"], "free_after_bytes": after.get("free_bytes"),
            "actual_free_space_delta_bytes": delta, "measured_net_free_delta_bytes": delta,
            "space_measurement": measurement, "hiberfil_state_after": file_after,
            "reversible": True, "notice": notice, "shell": False}


def execute_hibernation_change(
    plan: dict,
    confirmation: str = "",
    enable: bool = False,
    runner=subprocess.run,
    admin_check=None,
    root: str | None = None,
    timeout: int = 60,
) -> dict:
    """
    Explicitly turn hibernation off or back on.
    `enable=True` restores the Windows setting; it does not restore prior file size.
    """
    if confirmation != CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {CONFIRM_TOKEN}")
    if plan.get("schema") != "cdrivemaster.hibernation-plan.v1":
        raise ValueError("休眠管理计划格式不正确")
    if not _is_windows():
        raise OSError("休眠设置仅支持 Windows")
    if admin_check is None:
        import ctypes
        try:
            admin_check = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin_check = lambda: False
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")

    result = _apply_hibernation(plan, root=root, runner=runner, timeout=timeout,
        args=["/hibernate", "on" if enable else "off"], operation="HIBERNATION_TOGGLE",
        confirmation=CONFIRM_TOKEN, requested={"requested_enable": bool(enable)})
    return {**result, "schema": "cdrivemaster.hibernation-result.v1",
            "operation": "ENABLE_HIBERNATION" if enable else "DISABLE_HIBERNATION"}


HIBERNATION_MODE_CONFIRM_TOKEN = "CHANGE-HIBERNATION-MODE"
HIBERNATION_MODES = {
    "full": {
        "label": "完整休眠文件",
        "impact": "支持完整休眠；并支持快速启动及混合睡眠（具体取决于设备能力）。文件通常较大。",
    },
    "reduced": {
        "label": "精简休眠文件",
        "impact": "主要用于支持快速启动，不提供完整休眠/混合睡眠。通常比完整模式占用更少空间。",
    },
}


def build_hibernation_mode_plan(mode: str, root: str = "C:/") -> dict:
    """Read-only plan for selecting full or reduced hibernation-file mode."""
    normalized = str(mode).strip().lower()
    if normalized not in HIBERNATION_MODES:
        raise ValueError("模式必须为 full 或 reduced；关闭休眠请使用单独的关闭操作")
    path = Path(root) / "hiberfil.sys"
    try:
        stat = path.stat()
        exists, size, error = True, int(stat.st_size), None
    except FileNotFoundError:
        exists, size, error = False, 0, None
    except OSError as exc:
        exists, size, error = None, None, repr(exc)
    return {
        "schema": "cdrivemaster.hibernation-mode-plan.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": normalized,
        "mode_label": HIBERNATION_MODES[normalized]["label"],
        "hiberfil": str(path),
        "impact": HIBERNATION_MODES[normalized]["impact"],
        "hiberfil_exists": exists,
        "hiberfil_size_bytes": size,
        "estimated_reclaim_bytes": None,
        "requires_windows": True,
        "requires_administrator": True,
        "requires_explicit_confirmation": HIBERNATION_MODE_CONFIRM_TOKEN,
        "reversible": True,
        "reboot_required": False,
        "execution_enabled": True,
        "notice": "不同设备的休眠文件大小取决于内存、Windows 配置和模式；不预估固定释放量，执行后测量真实卷级空间变化。",
    }


def execute_hibernation_mode_change(
    plan: dict,
    *,
    confirmation: str = "",
    runner=subprocess.run,
    admin_check=None,
    root: str | None = None,
    timeout: int = 60,
) -> dict:
    """Apply full/reduced hiberfile type through powercfg; never disables hibernation."""
    if plan.get("schema") != "cdrivemaster.hibernation-mode-plan.v1":
        raise ValueError("休眠模式计划无效")
    mode = plan.get("mode")
    if mode not in HIBERNATION_MODES:
        raise ValueError("休眠模式无效")
    if confirmation != HIBERNATION_MODE_CONFIRM_TOKEN:
        raise PermissionError(f"必须输入确认短语 {HIBERNATION_MODE_CONFIRM_TOKEN}")
    if not _is_windows():
        raise OSError("休眠模式设置仅支持 Windows")
    if admin_check is None:
        import ctypes
        try:
            admin_check = lambda: bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin_check = lambda: False
    if not admin_check():
        raise PermissionError("需要管理员权限；本工具不会自动提权")
    result = _apply_hibernation(plan, root=root, runner=runner, timeout=timeout,
        args=["/hibernate", "/type", mode], operation="HIBERNATION_MODE_CHANGE",
        confirmation=HIBERNATION_MODE_CONFIRM_TOKEN, requested={"requested_mode": mode})
    return {**result, "schema": "cdrivemaster.hibernation-mode-result.v1", "mode": mode,
            "reboot_required": False, "hibernation_disabled": False}
