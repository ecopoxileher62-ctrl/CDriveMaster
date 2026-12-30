"""Set the real display scale factor through the DisplayConfig interface.

Windows 11 keeps the per monitor scale factor in the display stack, and the
``DISPLAYCONFIG_DEVICE_INFO_SET_DPI_SCALE`` record is the documented way to
change it.  The registry value that older systems used is ignored by a
running session, so the scale has to go through this interface to be real.

The structures are declared field by field because the layout has to match
the platform header exactly; a mismatch makes the call fail with an invalid
parameter error.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

QDC_ONLY_ACTIVE_PATHS = 2
GET_DPI_SCALE = -3
SET_DPI_SCALE = -4

SCALE_STEPS = {100: 0, 125: 1, 150: 2, 175: 3, 200: 4}
STEP_TO_PERCENT = {step: percent for percent, step in SCALE_STEPS.items()}


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class DISPLAYCONFIG_SOURCE_DEVICE_NAME(ctypes.Structure):
    class _HEADER(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("size", wintypes.DWORD),
            ("adapterId", LUID),
            ("id", wintypes.DWORD),
        ]

    _fields_ = [("header", _HEADER), ("viewGdiDeviceName", wintypes.WCHAR * 32)]


class DISPLAYCONFIG_DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("size", wintypes.DWORD),
        ("adapterId", LUID),
        ("id", wintypes.DWORD),
    ]


class DISPLAYCONFIG_GET_DPI_SCALE(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("scaleSteps", ctypes.c_int),
        ("minScaleSteps", ctypes.c_int),
        ("maxScaleSteps", ctypes.c_int),
    ]


class DISPLAYCONFIG_SET_DPI_SCALE(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("scaleSteps", ctypes.c_int),
        ("minScaleSteps", ctypes.c_int),
        ("maxScaleSteps", ctypes.c_int),
    ]


def _paths():
    """Return the active display paths with their device names."""
    user32 = ctypes.windll.user32
    path_count = wintypes.DWORD(0)
    mode_count = wintypes.DWORD(0)
    if user32.GetDisplayConfigBufferSizes(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(path_count),
                                         ctypes.byref(mode_count)) != 0:
        return []
    if path_count.value == 0:
        return []
    # The path array is 72 bytes per entry on the platform; a buffer of the
    # right size is filled by the call and the device names are read from it.
    raw = ctypes.create_string_buffer(path_count.value * 72)
    modes = ctypes.create_string_buffer(max(mode_count.value, 1) * 4096)
    topology = ctypes.c_void_p()
    user32.QueryDisplayConfig.argtypes = [
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p,
    ]
    user32.QueryDisplayConfig.restype = wintypes.DWORD
    code = user32.QueryDisplayConfig(QDC_ONLY_ACTIVE_PATHS, ctypes.byref(path_count), raw,
                                      ctypes.byref(mode_count), modes, ctypes.byref(topology))
    if code != 0:
        return []
    data = raw.raw
    results = []
    for index in range(path_count.value):
        chunk = data[index * 72:(index + 1) * 72]
        adapter = LUID.from_buffer_copy(chunk[0:8])
        source_id = int.from_bytes(chunk[8:12], "little")
        name = DISPLAYCONFIG_SOURCE_DEVICE_NAME()
        name.header.type = 1
        name.header.size = ctypes.sizeof(DISPLAYCONFIG_SOURCE_DEVICE_NAME)
        name.header.adapterId = adapter
        name.header.id = source_id
        user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.c_void_p]
        device = ""
        if user32.DisplayConfigGetDeviceInfo(ctypes.byref(name)) == 0:
            device = name.viewGdiDeviceName
        results.append((adapter, source_id, device))
    return results


def read_scale() -> dict | None:
    user32 = ctypes.windll.user32
    user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.c_void_p]
    for adapter, source_id, device in _paths():
        info = DISPLAYCONFIG_GET_DPI_SCALE()
        info.header.type = GET_DPI_SCALE
        info.header.size = ctypes.sizeof(DISPLAYCONFIG_GET_DPI_SCALE)
        info.header.adapterId = adapter
        info.header.id = source_id
        if user32.DisplayConfigGetDeviceInfo(ctypes.byref(info)) != 0:
            continue
        return {
            "device": device,
            "scale_steps": int(info.scaleSteps),
            "min_scale_steps": int(info.minScaleSteps),
            "max_scale_steps": int(info.maxScaleSteps),
            "percent": STEP_TO_PERCENT.get(int(info.scaleSteps)),
        }
    return None


def write_scale(percent: int) -> dict:
    user32 = ctypes.windll.user32
    user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.c_void_p]
    user32.DisplayConfigSetDeviceInfo.argtypes = [ctypes.c_void_p]
    results = []
    wanted = SCALE_STEPS[percent]
    for adapter, source_id, device in _paths():
        current = DISPLAYCONFIG_GET_DPI_SCALE()
        current.header.type = GET_DPI_SCALE
        current.header.size = ctypes.sizeof(DISPLAYCONFIG_GET_DPI_SCALE)
        current.header.adapterId = adapter
        current.header.id = source_id
        if user32.DisplayConfigGetDeviceInfo(ctypes.byref(current)) != 0:
            results.append({"device": device, "result": "reading the current scale failed"})
            continue
        if wanted < current.minScaleSteps or wanted > current.maxScaleSteps:
            results.append({
                "device": device,
                "result": f"step {wanted} is outside the allowed range "
                          f"{current.minScaleSteps}..{current.maxScaleSteps}",
            })
            continue
        setter = DISPLAYCONFIG_SET_DPI_SCALE()
        setter.header.type = SET_DPI_SCALE
        setter.header.size = ctypes.sizeof(DISPLAYCONFIG_SET_DPI_SCALE)
        setter.header.adapterId = adapter
        setter.header.id = source_id
        setter.scaleSteps = wanted
        setter.minScaleSteps = current.minScaleSteps
        setter.maxScaleSteps = current.maxScaleSteps
        code = user32.DisplayConfigSetDeviceInfo(ctypes.byref(setter))
        results.append({"device": device, "result": f"set device info exit {code}"})
    return {"requested_percent": percent, "devices": results}
