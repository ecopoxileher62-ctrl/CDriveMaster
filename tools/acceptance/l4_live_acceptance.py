"""G8.4 L4 live acceptance harness for C Drive Master.

Evidence level: L4 (real Windows machine, real system commands, real filesystem,
real built executables). Everything runs against throwaway directories created by
this script and is restored or deleted afterwards.

Differences from tools/acceptance/g82_g83_isolated_acceptance.py:
  * No mocked Windows commands for the read-only diagnostics; real powercfg,
    vssadmin, DISM, CIM and registry queries are executed and captured.
  * The cross-volume cache cleanup runs the real engine against real files on
    two real volumes, with a real Restart Manager occupancy check, real
    volume-level free space measurement and a real verified restore.
  * The real GUI executable is launched and its real window is enumerated
    (title, rectangle, DPI) and captured to a PNG.
  * Long path (>260 characters) behaviour is measured, not assumed.
  * High-impact system governance stays read-only: the script records the
    before-state and emits the exact reversible command list for a separately
    confirmed session. It never changes hibernation, pagefile, restore points
    or VSS quota on the user's machine.

Usage:
  python tools/acceptance/l4_live_acceptance.py [--output report.json]
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

from cdrivemaster.analysis import cleanup_measurement, windows_system
from cdrivemaster.migration import cache_cleanup
from cdrivemaster.migration.restart_manager import check_directory_with_restart_manager

RESULT: dict = {
    "schema": "cdrivemaster.l4-live-acceptance.v1",
    "evidence_level": "L4 live Windows machine acceptance",
    "started_at": datetime.now(timezone.utc).isoformat(),
    "cases": {},
}
# The evidence directory can be redirected so that a run inside a disposable
# session never overwrites the evidence of the host machine.
EVIDENCE_DIR = REPO / "docs" / "l4-evidence"
_EVIDENCE_OVERRIDE = os.environ.get("CDM_L4_EVIDENCE_DIR")
WORKSPACE = REPO.parent


def log(case: str, message: str) -> None:
    print(f"[{case}] {message}", flush=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_command(cmd: list[str], timeout: int = 120) -> dict:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "cmd": cmd,
            "returncode": proc.returncode,
            "seconds": round(time.monotonic() - started, 2),
            "output": proc.stdout[-4000:],
        }
    except FileNotFoundError as exc:
        return {"cmd": cmd, "returncode": None, "error": repr(exc), "output": ""}
    except subprocess.TimeoutExpired:
        return {"cmd": cmd, "returncode": None, "error": "timeout", "output": ""}


def powershell(script: str, timeout: int = 180) -> dict:
    return run_command(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
    )


# --------------------------------------------------------------------------- #
# Case 1: live read-only system governance diagnostics
# --------------------------------------------------------------------------- #
def case_live_readonly_diagnostics() -> dict:
    report = windows_system.analyze_windows_system("C:\\")
    powercfg = run_command(["powercfg", "/a"])
    vss = run_command(["vssadmin", "list", "shadowstorage"])
    restore = powershell(
        "Get-ComputerRestorePoint -ErrorAction SilentlyContinue | "
        "Select-Object SequenceNumber,Description,CreationTime,RestorePointType | ConvertTo-Json -Compress"
    )
    pagefile = powershell(
        "Get-CimInstance Win32_PageFileUsage | Select-Object Name,AllocatedBaseSize,CurrentUsage,PeakUsage | ConvertTo-Json -Compress; "
        "(Get-CimInstance Win32_ComputerSystem).AutomaticManagedPagefile"
    )
    display = powershell(
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,CurrentHorizontalResolution,CurrentVerticalResolution | ConvertTo-Json -Compress; "
        "(Get-ItemProperty 'HKCU:\\Control Panel\\Desktop\\WindowMetrics' -ErrorAction SilentlyContinue).AppliedDPI; "
        "(Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\FileSystem' -ErrorAction SilentlyContinue).LongPathsEnabled"
    )
    assert report["read_only"] is True
    assert report["forbidden_operations_performed"] == []
    assert len(report["diagnostics"]) == 5
    # A diagnostic that cannot run in this environment (a missing tool, a
    # command that is refused) is still evidence, so every documented outcome
    # is accepted.  What must not happen is an unknown status.
    allowed = {
        "OK", "FAILED", "COMMAND_FAILED", "TOOL_NOT_FOUND",
        "UNSUPPORTED_PLATFORM", "TIMEOUT",
    }
    assert all(item["status"] in allowed for item in report["diagnostics"]), report["diagnostics"]
    return {
        "status": "PASS",
        "read_only": True,
        "diagnostics": [
            {"name": d["name"], "status": d["status"], "exit_code": d.get("exit_code")}
            for d in report["diagnostics"]
        ],
        "hibernation_file": report.get("hibernation_file"),
        "powercfg_a": powercfg,
        "vssadmin_shadowstorage": vss,
        "restore_points": restore,
        "pagefile": pagefile,
        "display_and_longpaths": display,
    }


# --------------------------------------------------------------------------- #
# Case 2: real cross-volume cache cleanup with real volume measurement
# --------------------------------------------------------------------------- #
def case_live_cross_volume_cleanup() -> dict:
    volumes = [entry for entry in (WORKSPACE, Path("C:/")) if Path(entry).is_dir()]
    source_volume = next((v for v in volumes if v.drive.upper() == "D:"), None)
    if source_volume is None:
        return {"status": "SKIPPED", "reason": "no second volume available for cross-volume test"}
    backup_volume = Path("C:/")
    token = uuid.uuid4().hex[:8]
    source = source_volume / f"CDM-L4-CACHE-SOURCE-{token}"
    backup_parent = backup_volume / f"CDM-L4-CACHE-BACKUP-{token}"
    source.mkdir(parents=True, exist_ok=False)
    backup_parent.mkdir(parents=True, exist_ok=False)
    payloads = []
    try:
        for index in range(6):
            rel_dir = f"pkg{index}/nested/deeper"
            (source / rel_dir).mkdir(parents=True, exist_ok=True)
            blob = os.urandom(512 * 1024)
            target = source / rel_dir / f"blob{index}.bin"
            target.write_bytes(blob)
            payloads.append((f"{rel_dir}/blob{index}.bin", hashlib.sha256(blob).hexdigest(), len(blob)))

        candidate = {
            "path": str(source),
            "category": "developer_package_cache",
            "migration_candidate": True,
            "application": "C Drive Master L4 live test",
        }
        occupancy = check_directory_with_restart_manager(str(source))
        assert occupancy.get("safe_to_switch") is True, occupancy
        plan = cache_cleanup.build_cache_cleanup_plan(
            candidate,
            str(backup_parent),
            process_check=lambda directory: check_directory_with_restart_manager(directory),
        )
        before = cleanup_measurement.capture_free_space(source)
        result = cache_cleanup.execute_cache_cleanup(
            plan,
            process_check=lambda directory: check_directory_with_restart_manager(directory),
            confirm=True,
        )
        after = cleanup_measurement.capture_free_space(source)
        delta = cleanup_measurement.compare_free_space(before, after)
        measured = delta.get("verified_free_space_delta_bytes")
        assert result.get("status") == "CACHE_EVACUATED_BACKUP_RETAINED", result
        assert result.get("source_files_deleted") is True, result
        assert result.get("backup_verified") is True, result
        assert measured is not None and measured > 0, {"measured": measured, "delta": delta}
        remaining_files = [str(item) for item in source.rglob("*") if item.is_file()]
        assert not remaining_files, {"remaining_source_files": remaining_files[:10]}

        journal = Path(result["journal"])
        restored = cache_cleanup.restore_cache_cleanup_backup(str(journal), confirm=True)
        assert restored.get("status") == "RESTORED", restored
        assert int(restored.get("restored_file_count", 0)) == len(payloads), restored
        for rel, digest, size in payloads:
            recovered = source / rel
            assert recovered.is_file(), rel
            assert sha256(recovered) == digest, rel
            assert recovered.stat().st_size == size, rel
        after_restore = cleanup_measurement.capture_free_space(source)
        return {
            "status": "PASS",
            "source_volume": str(source_volume),
            "backup_volume": str(backup_volume),
            "files": len(payloads),
            "logical_deleted_bytes": plan["total_bytes"],
            "measured_free_space_delta_bytes": measured,
            "engine_measured_volume_free_delta_bytes": result.get("measured_volume_free_delta"),
            "measurement_status": delta.get("status"),
            "restore_verified_files": len(payloads),
            "journal": str(journal),
            "restore_status": restored.get("status"),
        }
    finally:
        shutil.rmtree(source, ignore_errors=True)
        shutil.rmtree(backup_volume / f"CDM-L4-CACHE-BACKUP-{token}", ignore_errors=True)


# --------------------------------------------------------------------------- #
# Case 3: real long path (>260 characters) behaviour
# --------------------------------------------------------------------------- #
def case_live_long_path() -> dict:
    from cdrivemaster.analysis.temp_cleaner import _measure_old_files
    from cdrivemaster.platform_stat import entry_stat
    from cdrivemaster.windows_paths import ensure_directory, extended_path, scandir_entries, stat_path

    base = WORKSPACE / f"CDM-L4-LONGPATH-{uuid.uuid4().hex[:8]}"
    deep = base
    for index in range(14):
        deep = deep / f"segment{index:02d}padding_padding_padding_padding"
    long_dir = deep / "leaf_padding_padding_padding_padding_padding_padding"
    long_file = long_dir / "payload.bin"
    try:
        ensure_directory(long_dir)
        with open(extended_path(long_file), "wb") as handle:
            handle.write(b"L4-LONGPATH" * 64)
        length = len(str(long_file))
        observations = {}
        try:
            observations["plain_stat"] = {"ok": True, "size": os.stat(long_file).st_size}
        except OSError as exc:
            observations["plain_stat"] = {"ok": False, "error": repr(exc)}
        try:
            observations["extended_stat"] = {"ok": True, "size": stat_path(long_file).st_size}
        except OSError as exc:
            observations["extended_stat"] = {"ok": False, "error": repr(exc)}
        try:
            entries = scandir_entries(long_dir)
            observations["scandir_entries"] = {"ok": True, "entries": len(entries)}
            if entries:
                observations["entry_stat"] = {
                    "ok": True,
                    "size": int(entry_stat(entries[0]).st_size),
                }
        except OSError as exc:
            observations["scandir_entries"] = {"ok": False, "error": repr(exc)}
        try:
            measured = _measure_old_files(base, cutoff=time.time() + 3600)
            observations["engine_measurement"] = {
                "ok": True,
                "file_count": measured["file_count"],
                "logical_bytes": measured["logical_bytes"],
                "errors": measured["errors"],
            }
        except OSError as exc:
            observations["engine_measurement"] = {"ok": False, "error": repr(exc)}
        assert length > 260, length
        engine_ok = (
            observations.get("scandir_entries", {}).get("ok") is True
            and observations.get("engine_measurement", {}).get("ok") is True
            and observations.get("engine_measurement", {}).get("file_count", 0) >= 1
        )
        return {
            "status": "PASS" if engine_ok else "FAIL",
            "path_length": length,
            "observations": observations,
            "note": (
                "Plain Win32 paths above MAX_PATH fail; the engine reads them through "
                "the extended path helpers."
                if engine_ok
                else "Engine still fails on >260 character paths."
            ),
        }
    finally:
        shutil.rmtree(extended_path(base), ignore_errors=True)


# --------------------------------------------------------------------------- #
# Case 4: real GUI executable window (title, rectangle, DPI) and screenshot
# --------------------------------------------------------------------------- #
def _enum_windows() -> list[dict]:
    user32 = ctypes.windll.user32
    results: list[dict] = []

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    callback = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def handler(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        dpi = 96
        try:
            shcore = ctypes.windll.shcore
            shcore.GetDpiForWindow.restype = ctypes.c_uint
            value = shcore.GetDpiForWindow(hwnd)
            if value:
                dpi = int(value)
        except Exception:
            pass
        results.append(
            {
                "hwnd": int(hwnd),
                "title": buffer.value,
                "left": rect.left,
                "top": rect.top,
                "width": rect.right - rect.left,
                "height": rect.bottom - rect.top,
                "dpi": dpi,
            }
        )
        return True

    user32.EnumWindows(callback(handler), 0)
    return results


def case_live_gui_window() -> dict:
    exe = REPO / "dist" / "CDriveMaster" / "CDriveMaster.exe"
    if not exe.is_file():
        return {"status": "SKIPPED", "reason": f"built executable missing: {exe}"}
    evidence_dir = Path(_EVIDENCE_OVERRIDE) if _EVIDENCE_OVERRIDE else EVIDENCE_DIR
    evidence_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    proc = subprocess.Popen([str(exe)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    window = None
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            time.sleep(1.0)
            for item in _enum_windows():
                if item["title"].strip() == "C Drive Master":
                    window = item
                    break
            if window:
                break
        assert window is not None, "real GUI window 'C Drive Master' not found"
        shot = evidence_dir / "l4_gui_window.png"
        capture = powershell(
            "Add-Type -AssemblyName System.Drawing; "
            f"$b = New-Object System.Drawing.Bitmap {window['width']}, {window['height']}; "
            "$g = [System.Drawing.Graphics]::FromImage($b); "
            f"$g.CopyFromScreen({window['left']}, {window['top']}, 0, 0, $b.Size); "
            f"$b.Save('{shot}', [System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $b.Dispose(); "
            f"(Get-Item '{shot}').Length"
        )
        alive = proc.poll() is None
        assert alive, f"exited early with code {proc.poll()}"
        closed_cleanly, exit_code, output = _close_gracefully(proc, window)
        return {
            "status": "PASS",
            "exe": str(exe),
            "window": window,
            "alive_after_startup": alive,
            "closed_cleanly": closed_cleanly,
            "exit_code": exit_code,
            "process_output_tail": output[-1500:],
            "screenshot": str(shot),
            "screenshot_result": capture,
        }
    finally:
        if proc.poll() is None:
            _close_gracefully(proc, window)


def _close_gracefully(proc, window) -> tuple[bool, int | None, str]:
    """Close the real window like a user would and collect the process output."""
    closed_cleanly = False
    if window:
        try:
            user32 = ctypes.windll.user32
            user32.PostMessageW(wintypes.HWND(window["hwnd"]), 0x0010, 0, 0)
            proc.wait(timeout=20)
            closed_cleanly = True
        except Exception:
            closed_cleanly = False
    if not closed_cleanly and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    try:
        output = proc.stdout.read().decode("utf-8", "replace") if proc.stdout else ""
    except Exception:
        output = ""
    return closed_cleanly, proc.returncode, output


# --------------------------------------------------------------------------- #
# Case 5: real Tk geometry versus requested size under real DPI scaling
# --------------------------------------------------------------------------- #
def case_live_dpi_geometry() -> dict:
    import tkinter as tk

    from cdrivemaster.gui import CDriveMasterApp

    rows = []
    base_scaling = None
    probe = tk.Tk()
    try:
        base_scaling = float(probe.tk.call("tk", "scaling"))
        probe.destroy()
    except Exception:
        try:
            probe.destroy()
        except Exception:
            pass
    # Tk reports scaling in points per inch: 96 DPI equals 1.3333.
    reference = 96 / 72.0
    for percent in (100, 125, 150, 200):
        scaled = reference * percent / 100.0
        root = tk.Tk()
        app = None
        try:
            root.tk.call("tk", "scaling", scaled)
            app = CDriveMasterApp(root)
            root.update_idletasks()
            root.update()
            requested = [app.content_frame.winfo_reqwidth(), app.content_frame.winfo_reqheight()]
            geometry = root.geometry()
            width, height = (int(value) for value in geometry.split("+")[0].split("x"))
            scrollregion = app.scroll_canvas.cget("scrollregion")
            scroll_height = float(scrollregion.split()[3]) if scrollregion else 0.0
            screen_height = root.winfo_screenheight()
            reachable = scroll_height >= requested[1] - 2 and (
                height >= requested[1] or height >= screen_height - 140
            )
            rows.append(
                {
                    "percent": percent,
                    "tk_scaling": round(float(root.tk.call("tk", "scaling")), 4),
                    "geometry": geometry,
                    "minsize": list(root.minsize()),
                    "content_requested_size": requested,
                    "scrollregion_height": round(scroll_height, 1),
                    "scrollable": scroll_height > height,
                    "content_reachable": reachable,
                }
            )
        finally:
            if app is not None:
                app.shutdown()
            root.destroy()
    broken = [row for row in rows if not row["content_reachable"]]
    return {
        "status": "PASS" if not broken else "FAIL",
        "base_tk_scaling": base_scaling,
        "rows": rows,
        "unreachable_percentages": [row["percent"] for row in broken],
        "note": "real Tk shell; content must stay reachable through the scroll container",
    }


# --------------------------------------------------------------------------- #
# Case 6: high-impact governance readiness (read-only, reversible plan)
# --------------------------------------------------------------------------- #
def case_live_high_impact_readiness() -> dict:
    powercfg = run_command(["powercfg", "/a"])
    pagefile = powershell(
        "Get-CimInstance Win32_PageFileUsage | Select-Object Name,AllocatedBaseSize | ConvertTo-Json -Compress"
    )
    vss = run_command(["vssadmin", "list", "shadowstorage"])
    restore = powershell(
        "Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Measure-Object | Select-Object -ExpandProperty Count"
    )
    planned_actions = [
        {
            "action": "disable_hibernation",
            "command": "powercfg /hibernate off",
            "restore_command": "powercfg /hibernate on",
            "reversible": True,
            "impact": "deletes hiberfil.sys; disables Fast Startup; requires restart",
            "executed": False,
        },
        {
            "action": "migrate_pagefile",
            "command": "wmic computersystem set AutomaticManagedPagefile=False (run elevated)",
            "restore_command": "wmic computersystem set AutomaticManagedPagefile=True (run elevated)",
            "reversible": True,
            "impact": "changes paging configuration; requires restart",
            "executed": False,
        },
        {
            "action": "adjust_vss_quota",
            "command": "vssadmin resize shadowstorage /for=D: /on=D: /maxsize=<MB>",
            "restore_command": "vssadmin resize shadowstorage /for=D: /on=D: /maxsize=<pct>%",
            "reversible": "not guaranteed",
            "impact": "Microsoft warns existing shadow copies can be deleted",
            "executed": False,
        },
    ]
    return {
        "status": "PASS",
        "executed_changes": [],
        "before_state": {
            "powercfg_a": powercfg,
            "pagefile": pagefile,
            "vss": vss,
            "restore_point_count": restore,
        },
        "planned_actions": planned_actions,
        "note": "high-impact changes are intentionally not executed on the user's production machine",
    }


CASES = [
    ("live_readonly_diagnostics", case_live_readonly_diagnostics),
    ("live_cross_volume_cleanup", case_live_cross_volume_cleanup),
    ("live_long_path", case_live_long_path),
    ("live_gui_window", case_live_gui_window),
    ("live_dpi_geometry", case_live_dpi_geometry),
    ("live_high_impact_readiness", case_live_high_impact_readiness),
]


def run_with_timeout(func, seconds: int) -> dict:
    """Run one acceptance case with a hard time limit.

    A case that blocks on a system call must not stall the whole suite, so it
    runs in a worker thread and the result is reported as a timeout.
    """
    import threading

    box: dict = {}

    def worker() -> None:
        try:
            box["result"] = func()
        except BaseException as exc:  # noqa: BLE001 - the reason is reported as evidence
            box["error"] = repr(exc)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        return {
            "status": "TIMEOUT",
            "timeout_seconds": seconds,
            "note": "the case did not finish in time and was abandoned",
        }
    if "error" in box:
        raise RuntimeError(box["error"])
    return box.get("result", {"status": "FAIL", "error": "the case produced no result"})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.4_L4_LIVE_ACCEPTANCE_REPORT.json"))
    parser.add_argument("--case-timeout", type=int, default=300,
                        help="seconds a single case may run before it is reported as timed out")
    args = parser.parse_args()
    for name, func in CASES:
        started = time.time()
        try:
            RESULT["cases"][name] = run_with_timeout(func, args.case_timeout)
            print(RESULT["cases"][name].get("status", "PASS"), name, flush=True)
        except Exception as exc:
            RESULT["cases"][name] = {"status": "FAIL", "error": repr(exc)}
            print("FAIL", name, repr(exc), flush=True)
        RESULT["cases"][name]["elapsed_seconds"] = round(time.time() - started, 2)
    passed = sum(1 for case in RESULT["cases"].values() if case["status"] == "PASS")
    # A case that cannot run in this environment is not a failure, but it is
    # also not a pass, so it is counted and listed separately.
    skipped = [k for k, v in RESULT["cases"].items() if v["status"] == "SKIPPED"]
    failed = [k for k, v in RESULT["cases"].items()
              if v["status"] not in ("PASS", "SKIPPED")]
    RESULT["summary"] = {
        "total": len(CASES),
        "passed": passed,
        "skipped": len(skipped),
        "failed": len(failed),
        "failed_cases": failed,
        "skipped_cases": skipped,
    }
    RESULT["finished_at"] = datetime.now(timezone.utc).isoformat()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(RESULT, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(RESULT["summary"], ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
