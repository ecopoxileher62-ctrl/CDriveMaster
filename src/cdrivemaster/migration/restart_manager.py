from __future__ import annotations

import os
from pathlib import Path

ERROR_MORE_DATA = 234
ERROR_SUCCESS = 0


def check_directory_with_restart_manager(directory: str, max_files: int = 50_000, api=None) -> dict:
    """
    Windows Restart Manager resource check.

    Every regular file under the selected directory is registered as a resource.
    If enumeration is incomplete, Restart Manager is unavailable, or any API call
    fails, safe_to_switch is False. This function never shuts down applications.
    """
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("目标必须是已存在目录")
    if os.name != "nt" and api is None:
        return {
            "status": "UNSUPPORTED_PLATFORM", "safe_to_switch": False,
            "directory": str(root), "processes": [],
            "errors": ["Windows Restart Manager 仅支持 Windows"],
            "shutdown_requested": False,
        }

    files = []
    errors = []
    stack = [root]
    truncated = False
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        attrs = int(getattr(st, "st_file_attributes", 0))
                        if entry.is_symlink() or (attrs & 0x400):
                            errors.append(f"跳过重解析点：{entry.path}")
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            files.append(str(Path(entry.path).resolve(strict=True)))
                            if len(files) > max_files:
                                truncated = True
                                stack.clear()
                                break
                    except OSError as exc:
                        errors.append(f"{entry.path}: {exc!r}")
        except OSError as exc:
            errors.append(f"{current}: {exc!r}")

    if truncated or errors:
        return {
            "status": "UNKNOWN", "safe_to_switch": False,
            "directory": str(root), "registered_file_count": 0,
            "processes": [], "errors": errors[:1000],
            "truncated": truncated, "shutdown_requested": False,
            "notice": "目录清单不完整，按不安全处理。",
        }

    if api is None:
        try:
            api = _WindowsRestartManager()
        except Exception as exc:
            return {
                "status": "UNKNOWN", "safe_to_switch": False,
                "directory": str(root), "registered_file_count": 0,
                "processes": [], "errors": [repr(exc)],
                "shutdown_requested": False,
            }

    try:
        processes = api.query_resources(files)
        return {
            "status": "IN_USE" if processes else "NO_MATCHING_PROCESS",
            "safe_to_switch": not bool(processes),
            "directory": str(root),
            "registered_file_count": len(files),
            "processes": processes,
            "errors": [],
            "truncated": False,
            "shutdown_requested": False,
            "notice": "Restart Manager 只查询资源占用；不会请求关闭、重启或终止任何进程。",
        }
    except Exception as exc:
        return {
            "status": "UNKNOWN", "safe_to_switch": False,
            "directory": str(root), "registered_file_count": len(files),
            "processes": [], "errors": [repr(exc)],
            "shutdown_requested": False,
        }


class _WindowsRestartManager:
    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self.ctypes = ctypes
        self.wintypes = wintypes
        self.rm = ctypes.WinDLL("Rstrtmgr.dll")
        self.kernel32 = ctypes.WinDLL("Kernel32.dll", use_last_error=True)

        class RM_UNIQUE_PROCESS(ctypes.Structure):
            _fields_ = [
                ("dwProcessId", wintypes.DWORD),
                ("ProcessStartTime", wintypes.FILETIME),
            ]

        class RM_PROCESS_INFO(ctypes.Structure):
            _fields_ = [
                ("Process", RM_UNIQUE_PROCESS),
                ("strAppName", wintypes.WCHAR * 256),
                ("strServiceShortName", wintypes.WCHAR * 64),
                ("ApplicationType", ctypes.c_int),
                ("AppStatus", wintypes.ULONG),
                ("TSSessionId", wintypes.DWORD),
                ("bRestartable", wintypes.BOOL),
            ]

        self.RM_PROCESS_INFO = RM_PROCESS_INFO
        self.rm.RmStartSession.argtypes = [
            ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.LPWSTR
        ]
        self.rm.RmStartSession.restype = wintypes.DWORD
        self.rm.RmRegisterResources.argtypes = [
            wintypes.DWORD, wintypes.UINT, ctypes.POINTER(wintypes.LPCWSTR),
            wintypes.UINT, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p
        ]
        self.rm.RmRegisterResources.restype = wintypes.DWORD
        self.rm.RmGetList.argtypes = [
            wintypes.DWORD, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
            ctypes.POINTER(RM_PROCESS_INFO), ctypes.POINTER(wintypes.DWORD)
        ]
        self.rm.RmGetList.restype = wintypes.DWORD
        self.rm.RmEndSession.argtypes = [wintypes.DWORD]
        self.rm.RmEndSession.restype = wintypes.DWORD

    def query_resources(self, files: list[str]) -> list[dict]:
        if not files:
            return []
        ctypes, wt = self.ctypes, self.wintypes
        handle = wt.DWORD()
        key = ctypes.create_unicode_buffer(33)
        rc = self.rm.RmStartSession(ctypes.byref(handle), 0, key)
        if rc != ERROR_SUCCESS:
            raise OSError(f"RmStartSession failed: {rc}")
        try:
            resources = (wt.LPCWSTR * len(files))(*files)
            rc = self.rm.RmRegisterResources(
                handle, len(files), resources, 0, None, 0, None
            )
            if rc != ERROR_SUCCESS:
                raise OSError(f"RmRegisterResources failed: {rc}")

            needed, count, reboot_reasons = wt.UINT(0), wt.UINT(0), wt.DWORD(0)
            rc = self.rm.RmGetList(
                handle, ctypes.byref(needed), ctypes.byref(count), None,
                ctypes.byref(reboot_reasons)
            )
            if rc == ERROR_SUCCESS and needed.value == 0:
                return []
            if rc != ERROR_MORE_DATA:
                raise OSError(f"RmGetList sizing failed: {rc}")

            for _ in range(3):
                count = wt.UINT(needed.value)
                rows = (self.RM_PROCESS_INFO * count.value)()
                rc = self.rm.RmGetList(
                    handle, ctypes.byref(needed), ctypes.byref(count), rows,
                    ctypes.byref(reboot_reasons)
                )
                if rc == ERROR_SUCCESS:
                    return [
                        {
                            "pid": int(rows[i].Process.dwProcessId),
                            "application": rows[i].strAppName,
                            "service": rows[i].strServiceShortName,
                            "application_type": int(rows[i].ApplicationType),
                            "restartable": bool(rows[i].bRestartable),
                        }
                        for i in range(count.value)
                    ]
                if rc != ERROR_MORE_DATA:
                    raise OSError(f"RmGetList failed: {rc}")
            raise RuntimeError("Restart Manager 进程列表持续变化，无法得到稳定结果")
        finally:
            self.rm.RmEndSession(handle)
