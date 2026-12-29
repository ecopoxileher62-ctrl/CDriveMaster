from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path

IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
OPEN_EXISTING = 3
FSCTL_GET_REPARSE_POINT = 0x000900A8
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


def _reject_cmd_metacharacters(value: str) -> None:
    # mklink is a cmd.exe built-in. Refuse paths that could alter cmd parsing.
    forbidden = set('"&|<>^()%!\r\n')
    if any(ch in forbidden for ch in value):
        raise ValueError("路径含 cmd.exe 元字符；为避免命令注入，拒绝创建 Junction")


def get_reparse_tag(path: str | Path) -> int:
    if os.name != "nt":
        raise OSError("仅支持 Windows")
    p = str(Path(path).absolute())
    kernel32 = ctypes.WinDLL("Kernel32.dll", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p
    ]
    create.restype = ctypes.c_void_p
    handle = create(
        p, 0, 0x1 | 0x2 | 0x4, None, OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS, None
    )
    if handle == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer = ctypes.create_string_buffer(16 * 1024)
        returned = ctypes.c_uint32()
        ok = kernel32.DeviceIoControl(
            handle, FSCTL_GET_REPARSE_POINT, None, 0, buffer,
            len(buffer), ctypes.byref(returned), None
        )
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return int.from_bytes(buffer.raw[:4], "little")
    finally:
        kernel32.CloseHandle(handle)


def is_directory_junction(path: str | Path) -> bool:
    try:
        return get_reparse_tag(path) == IO_REPARSE_TAG_MOUNT_POINT
    except (OSError, ValueError):
        return False


def create_directory_junction(link_path: str | Path, target_path: str | Path) -> dict:
    """
    Create a Windows directory Junction using mklink /J.
    This primitive is intentionally not wired to the GUI or automatic migration.
    """
    if os.name != "nt":
        raise OSError("Junction 仅支持 Windows")
    link = Path(link_path).absolute()
    target = Path(target_path).resolve(strict=True)
    if not target.is_dir():
        raise ValueError("Junction 目标必须是已存在目录")
    if link.exists() or link.is_symlink():
        raise FileExistsError(link)
    _reject_cmd_metacharacters(str(link))
    _reject_cmd_metacharacters(str(target))

    command = f'mklink /J "{link}" "{target}"'
    cp = subprocess.run(
        ["cmd.exe", "/d", "/c", command],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=30, shell=False, check=False,
    )
    if cp.returncode != 0 or not is_directory_junction(link):
        raise OSError(
            f"Junction 创建或标签验证失败，退出码 {cp.returncode}；"
            f"stdout={cp.stdout[-1000:]!r}; stderr={cp.stderr[-1000:]!r}"
        )
    resolved = link.resolve(strict=True)
    if os.path.normcase(str(resolved)) != os.path.normcase(str(target)):
        raise RuntimeError("Junction 解析目标与预期不一致")
    return {
        "status": "JUNCTION_CREATED_AND_VERIFIED",
        "link": str(link), "target": str(target),
        "reparse_tag": hex(get_reparse_tag(link)),
        "command": "mklink /J (shell=False; path metacharacters rejected)",
    }
