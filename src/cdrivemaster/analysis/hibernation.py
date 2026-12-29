from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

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


def execute_hibernation_change(
    plan: dict,
    confirmation: str = "",
    enable: bool = False,
    runner=subprocess.run,
    admin_check=None,
    root: str = "C:/",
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

    before = shutil.disk_usage(root).free
    hiberfil = Path(root) / "hiberfil.sys"
    try:
        st = hiberfil.stat()
        file_before = {"exists": True, "size_bytes": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
    except FileNotFoundError:
        file_before = {"exists": False, "size_bytes": 0}
    before_state = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "free_bytes": int(before),
        "hiberfil": str(hiberfil),
        "hiberfil_state": file_before,
        "requested_enable": bool(enable),
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="HIBERNATION_TOGGLE",
        phase="PREPARED",
        status="PENDING",
        before=before_state,
        details={"requires_confirmation": CONFIRM_TOKEN, "reversible": True},
    )
    executable = shutil.which("powercfg.exe") or "powercfg.exe"
    argv = [executable, "/hibernate", "on" if enable else "off"]
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        after = shutil.disk_usage(root).free
        try:
            st_after = hiberfil.stat()
            file_after = {"exists": True, "size_bytes": int(st_after.st_size), "mtime_ns": int(st_after.st_mtime_ns)}
        except FileNotFoundError:
            file_after = {"exists": False, "size_bytes": 0}
        status = "SUCCEEDED" if cp.returncode == 0 else "FAILED"
        after_state = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "free_bytes": int(after),
            "hiberfil_state": file_after,
            "actual_free_space_delta_bytes": int(after - before),
            "exit_code": int(cp.returncode),
        }
        journal_final = persist_system_change_record(
            operation="HIBERNATION_TOGGLE", phase="COMPLETED", status=status,
            before=before_state, after=after_state,
            details={"record_id": journal["record_id"], "stdout": (cp.stdout or "")[-2000:],
                     "stderr": (cp.stderr or "")[-2000:]},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.hibernation-result.v1",
            "status": status,
            "operation": "ENABLE_HIBERNATION" if enable else "DISABLE_HIBERNATION",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-6000:],
            "stderr": (cp.stderr or "")[-3000:],
            "free_before_bytes": before,
            "free_after_bytes": after,
            "actual_free_space_delta_bytes": after - before,
            "reversible": True,
            "notice": (
                "设置已开启；Windows 可能重新创建 hiberfil.sys。"
                if enable else
                "休眠已关闭；空间变化以实际测量为准。快速启动可能受影响。"
            ),
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="HIBERNATION_TOGGLE", phase="INTERRUPTED", status="TIMEOUT",
            before=before_state, details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.hibernation-result.v1",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "status": "TIMEOUT",
            "error": repr(exc),
            "reversible": True,
            "notice": "先检查 powercfg 状态，不要连续重复执行。",
        }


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
    root: str = "C:/",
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
    before = shutil.disk_usage(root).free
    hiberfil = Path(root) / "hiberfil.sys"
    try:
        st = hiberfil.stat()
        file_before = {"exists": True, "size_bytes": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
    except FileNotFoundError:
        file_before = {"exists": False, "size_bytes": 0}
    before_state = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "free_bytes": int(before),
        "hiberfil": str(hiberfil),
        "hiberfil_state": file_before,
        "requested_mode": mode,
        "plan": plan,
    }
    journal = persist_system_change_record(
        operation="HIBERNATION_MODE_CHANGE", phase="PREPARED", status="PENDING",
        before=before_state,
        details={"requires_confirmation": HIBERNATION_MODE_CONFIRM_TOKEN, "reversible": True},
    )
    executable = shutil.which("powercfg.exe") or "powercfg.exe"
    argv = [executable, "/hibernate", "/type", mode]
    try:
        cp = runner(
            argv, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False, shell=False
        )
        after = shutil.disk_usage(root).free
        success = cp.returncode == 0
        try:
            st_after = hiberfil.stat()
            file_after = {"exists": True, "size_bytes": int(st_after.st_size), "mtime_ns": int(st_after.st_mtime_ns)}
        except FileNotFoundError:
            file_after = {"exists": False, "size_bytes": 0}
        after_state = {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "free_bytes": int(after),
            "hiberfil_state": file_after,
            "actual_free_space_delta_bytes": int(after - before),
            "exit_code": int(cp.returncode),
        }
        journal_final = persist_system_change_record(
            operation="HIBERNATION_MODE_CHANGE", phase="COMPLETED",
            status="SUCCEEDED" if success else "FAILED",
            before=before_state, after=after_state,
            details={"record_id": journal["record_id"], "stdout": (cp.stdout or "")[-2000:],
                     "stderr": (cp.stderr or "")[-2000:]},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.hibernation-mode-result.v1",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "status": "SUCCEEDED" if success else "FAILED",
            "mode": mode,
            "exit_code": cp.returncode,
            "stdout": (cp.stdout or "")[-6000:],
            "stderr": (cp.stderr or "")[-3000:],
            "free_before_bytes": before,
            "free_after_bytes": after,
            "actual_free_space_delta_bytes": after - before,
            "reboot_required": False,
            "hibernation_disabled": False,
            "reversible": True,
            "notice": (
                f"已请求切换为{HIBERNATION_MODES[mode]['label']}；请重新扫描 hiberfil.sys 并确认睡眠选项。"
                if success else "Windows 未接受该设置；未将操作报告为成功。"
            ),
            "shell": False,
        }
    except subprocess.TimeoutExpired as exc:
        journal_final = persist_system_change_record(
            operation="HIBERNATION_MODE_CHANGE", phase="INTERRUPTED", status="TIMEOUT",
            before=before_state, details={"record_id": journal["record_id"], "error": repr(exc)},
            record_id=journal["record_id"],
        )
        return {
            "schema": "cdrivemaster.hibernation-mode-result.v1",
            "journal_path": journal_final["journal_path"],
            "journal_persisted": journal_final["persisted"],
            "status": "TIMEOUT",
            "error": repr(exc),
            "hibernation_disabled": False,
            "notice": "命令超时；先重新读取 powercfg /a 与 hiberfil.sys 状态，不要重复执行。",
        }
