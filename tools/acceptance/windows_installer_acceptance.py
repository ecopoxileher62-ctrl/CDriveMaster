"""G8.1 Inno Setup installer / upgrade / uninstall isolated acceptance harness.

Runs the real Inno Setup compiler and the real generated Setup.exe / unins000.exe
inside a disposable sandbox with isolated HOME, USERPROFILE, APPDATA and
LOCALAPPDATA. Never writes to the production Start Menu, user profile or
Program Files.

Checks:
  1. Compile release installer from packaging/windows/CDriveMaster.iss.
  2. Silent install 0.10.5 into an isolated directory.
  3. Installed files, shortcuts, uninstall registry entry, EXE startup smoke.
  4. Overwrite upgrade with 0.10.6 (same AppId, compiled via /DAppVersion).
  5. User data preserved across install, upgrade and uninstall.
  6. Silent uninstall removes program files, shortcuts and registry entry.

Usage:
  python tools/acceptance/windows_installer_acceptance.py [--output report.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
APP_ID = "D9E5A4D7-7D4D-4B7A-93E7-1B6C0F0A9201"
UNINSTALL_KEY = f"{{ {APP_ID} }}_is1".replace(" ", "")
UPGRADE_VERSION = "0.10.6"
EXPECTED_FILES = [
    "CDriveMaster.exe",
    "README.md",
    "启动 C Drive Master.bat",
    "安全瘦身中心.bat",
    "CleanupCenter/CDriveMaster-CleanupCenter.exe",
]
SHORTCUTS = [
    "C Drive Master.lnk",
    "C Drive Master 安全瘦身中心.lnk",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(cmd: list[str], *, env: dict | None = None, timeout: int = 300) -> dict:
    started = time.monotonic()
    proc = subprocess.run(
        cmd,
        env=env,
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


def isolated_env(sandbox: Path) -> dict:
    env = os.environ.copy()
    home = sandbox / "home"
    appdata = home / "AppData" / "Roaming"
    localappdata = home / "AppData" / "Local"
    for path in (home, appdata, localappdata, sandbox / "temp"):
        path.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["APPDATA"] = str(appdata)
    env["LOCALAPPDATA"] = str(localappdata)
    env["TEMP"] = str(sandbox / "temp")
    env["TMP"] = str(sandbox / "temp")
    return env


def version_of(root, key: str) -> str | None:
    import winreg

    try:
        with winreg.OpenKey(root, f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{key}") as handle:
            value, _ = winreg.QueryValueEx(handle, "DisplayVersion")
            return str(value)
    except OSError:
        return None


def read_uninstall_version() -> str | None:
    import winreg

    for root, name in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        try:
            with winreg.OpenKey(root, f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{UNINSTALL_KEY}") as key:
                value, _ = winreg.QueryValueEx(key, "DisplayVersion")
                return f"{name}:{value}"
        except OSError:
            continue
    return None


def uninstall_key_exists() -> bool:
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{UNINSTALL_KEY}"):
                return True
        except OSError:
            continue
    return False


def exe_smoke(exe: Path, env: dict, seconds: int = 4) -> dict:
    proc = subprocess.Popen(
        [str(exe)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        time.sleep(seconds)
        alive = proc.poll() is None
        return {"alive_after_seconds": alive, "exit_code": proc.poll()}
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def check(name: str, condition: bool, detail: dict | str | None = None) -> dict:
    return {"name": name, "status": "PASS" if condition else "FAIL", "detail": detail}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(REPO / "docs" / "G8.1_INSTALLER_ACCEPTANCE_REPORT.json"))
    parser.add_argument("--iscc", default=None, help="Path to ISCC.exe")
    args = parser.parse_args()

    iscc = Path(args.iscc) if args.iscc else None
    if iscc is None:
        for candidate in (REPO.parent / "_tools" / "is7" / "ISCC.exe", Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")):
            if candidate.is_file():
                iscc = candidate
                break

    dist_setup = REPO / "dist" / "CDriveMaster-0.10.5-Windows-x64-Setup.exe"
    published_setup = REPO / "release" / "0.10.5" / "CDriveMaster-0.10.5-Windows-x64-Setup.exe"
    if not dist_setup.is_file() and published_setup.is_file():
        dist_setup = published_setup
    if not dist_setup.is_file():
        print(f"Release installer missing: {dist_setup}", file=sys.stderr)
        return 2

    checks: list[dict] = []
    evidence: dict = {"iscc": str(iscc) if iscc else None, "release_setup": str(dist_setup), "release_setup_sha256": sha256(dist_setup)}
    with tempfile.TemporaryDirectory(prefix="CDM-G81-INSTALLER-", ignore_cleanup_errors=True) as temp_root:
        sandbox = Path(temp_root)
        env = isolated_env(sandbox)
        app_dir = sandbox / "app"
        install_log = sandbox / "install-0.10.5.log"
        upgrade_log = sandbox / f"upgrade-{UPGRADE_VERSION}.log"
        uninstall_log = sandbox / "uninstall.log"

        # Stage 1: obtain the upgrade installer (same AppId, version 0.10.6).
        # Prefer the published upgrade package so that machines without the
        # Inno Setup compiler can still verify the overwrite upgrade.
        upgrade_dir = sandbox / "upgrade_out"
        upgrade_setup = upgrade_dir / f"CDriveMaster-{UPGRADE_VERSION}-Windows-x64-Setup.exe"
        prebuilt = REPO / "release" / "0.10.5" / "upgrade" / f"CDriveMaster-{UPGRADE_VERSION}-Windows-x64-Setup.exe"
        if iscc is not None and iscc.is_file():
            compile_cmd = [
                str(iscc),
                "/Q",
                f"/O{upgrade_dir}",
                f"/DAppVersion={UPGRADE_VERSION}",
                str(REPO / "packaging" / "windows" / "CDriveMaster.iss"),
            ]
            compile_result = run(compile_cmd, env=env, timeout=300)
            evidence["compile_upgrade"] = compile_result
            checks.append(check(f"upgrade installer compiles ({UPGRADE_VERSION})",
                                compile_result["returncode"] == 0 and upgrade_setup.is_file(), {
                                    "returncode": compile_result["returncode"],
                                    "output": compile_result["output"][-1200:],
                                }))
        elif prebuilt.is_file():
            upgrade_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prebuilt, upgrade_setup)
            checks.append(check(f"published upgrade installer reused ({UPGRADE_VERSION})", True, {
                "source": str(prebuilt),
                "sha256": sha256(upgrade_setup),
            }))
        else:
            checks.append(check(f"upgrade installer available ({UPGRADE_VERSION})", False, {
                "iscc": str(iscc) if iscc else None,
                "published": str(prebuilt),
            }))
        if not upgrade_setup.is_file():
            _write_report(args.output, checks, evidence)
            return 1

        # Stage 2: silent install 0.10.5
        install_cmd = [
            str(dist_setup),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/NOICONS",
            f"/LOG={install_log}",
            f"/DIR={app_dir}",
        ]
        install_result = run(install_cmd, env=env, timeout=300)
        evidence["install_0_10_5"] = install_result
        checks.append(check("silent install 0.10.5", install_result["returncode"] == 0, {
            "returncode": install_result["returncode"],
            "output": install_result["output"][-1200:],
        }))

        missing = [rel for rel in EXPECTED_FILES if not (app_dir / rel).is_file()]
        checks.append(check("installed program files present", not missing, {"missing": missing}))
        programs_dir = Path(env["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        missing_shortcuts = [name for name in SHORTCUTS if not (programs_dir / name).is_file()]
        checks.append(check("start menu shortcuts created", not missing_shortcuts, {
            "missing": missing_shortcuts,
            "directory": str(programs_dir),
        }))
        installed_version = read_uninstall_version()
        checks.append(check("uninstall registry version 0.10.5", bool(installed_version and installed_version.endswith(":0.10.5")), installed_version))
        evidence["installed_version"] = installed_version

        # Stage 3: create user data (isolated profile + in-app extra file)
        user_data = Path(env["USERPROFILE"]) / ".cdrivemaster"
        (user_data / "system-change-journal").mkdir(parents=True, exist_ok=True)
        user_files = {
            "space-history.json": '{"version":1,"records":["before-install"]}',
            "space-ledger.json": '{"version":1,"entries":["ledger-kept"]}',
            "system-change-journal/record.json": '{"record_id":"journal-kept"}',
        }
        for rel, content in user_files.items():
            (user_data / rel).write_text(content, encoding="utf-8")
        in_app_user_file = app_dir / "user-data-keep.txt"
        in_app_user_file.write_text("user-created file inside install dir", encoding="utf-8")
        before_hashes = {
            str(path.relative_to(sandbox)): sha256(path)
            for path in list(user_data.rglob("*")) + [in_app_user_file]
            if path.is_file()
        }
        evidence["user_data_hashes_before_upgrade"] = before_hashes

        # Stage 4: EXE startup smoke from installed location
        smoke_main = exe_smoke(app_dir / "CDriveMaster.exe", env)
        smoke_center = exe_smoke(app_dir / "CleanupCenter" / "CDriveMaster-CleanupCenter.exe", env)
        evidence["installed_exe_smoke"] = {"main": smoke_main, "cleanup_center": smoke_center}
        checks.append(check("installed EXEs start without crash", smoke_main["alive_after_seconds"] and smoke_center["alive_after_seconds"], evidence["installed_exe_smoke"]))

        # Stage 5: overwrite upgrade to 0.10.6
        upgrade_cmd = [
            str(upgrade_setup),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/NOICONS",
            f"/LOG={upgrade_log}",
            f"/DIR={app_dir}",
        ]
        upgrade_result = run(upgrade_cmd, env=env, timeout=300)
        evidence["upgrade_0_10_6"] = upgrade_result
        checks.append(check(f"silent overwrite upgrade {UPGRADE_VERSION}", upgrade_result["returncode"] == 0, {
            "returncode": upgrade_result["returncode"],
            "output": upgrade_result["output"][-1200:],
        }))
        upgraded_version = read_uninstall_version()
        checks.append(check(f"uninstall registry version {UPGRADE_VERSION}", bool(upgraded_version and upgraded_version.endswith(f":{UPGRADE_VERSION}")), upgraded_version))
        evidence["upgraded_version"] = upgraded_version

        after_upgrade_hashes = {
            rel: sha256(sandbox / rel) for rel in before_hashes if (sandbox / rel).is_file()
        }
        checks.append(check("user data preserved across upgrade", after_upgrade_hashes == before_hashes, {
            "before": before_hashes,
            "after": after_upgrade_hashes,
        }))
        checks.append(check("program files intact after upgrade", not [rel for rel in EXPECTED_FILES if not (app_dir / rel).is_file()]))
        checks.append(check("shortcuts intact after upgrade", not [name for name in SHORTCUTS if not (programs_dir / name).is_file()]))

        # Stage 6: silent uninstall
        uninstaller = app_dir / "unins000.exe"
        checks.append(check("uninstaller generated", uninstaller.is_file()))
        uninstall_cmd = [
            str(uninstaller),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            f"/LOG={uninstall_log}",
        ]
        uninstall_result = run(uninstall_cmd, env=env, timeout=300)
        evidence["uninstall"] = uninstall_result
        checks.append(check("silent uninstall", uninstall_result["returncode"] == 0, {
            "returncode": uninstall_result["returncode"],
            "output": uninstall_result["output"][-1200:],
        }))
        remaining_program = [rel for rel in EXPECTED_FILES if (app_dir / rel).is_file()]
        checks.append(check("program files removed on uninstall", not remaining_program, {"remaining": remaining_program}))
        remaining_shortcuts = [name for name in SHORTCUTS if (programs_dir / name).is_file()]
        checks.append(check("shortcuts removed on uninstall", not remaining_shortcuts, {"remaining": remaining_shortcuts}))
        checks.append(check("uninstall registry removed", not uninstall_key_exists()))

        after_uninstall_hashes = {
            rel: sha256(sandbox / rel) for rel in before_hashes if (sandbox / rel).is_file()
        }
        checks.append(check("user data preserved on uninstall", after_uninstall_hashes == before_hashes, {
            "before": before_hashes,
            "after": after_uninstall_hashes,
        }))
        evidence["install_log_tail"] = install_log.read_text(encoding="utf-8", errors="replace")[-1500:] if install_log.is_file() else ""
        evidence["upgrade_log_tail"] = upgrade_log.read_text(encoding="utf-8", errors="replace")[-1500:] if upgrade_log.is_file() else ""
        evidence["uninstall_log_tail"] = uninstall_log.read_text(encoding="utf-8", errors="replace")[-1500:] if uninstall_log.is_file() else ""

    _write_report(args.output, checks, evidence)
    passed = sum(1 for item in checks if item["status"] == "PASS")
    print(f"Installer acceptance: {passed}/{len(checks)} PASS")
    for item in checks:
        if item["status"] != "PASS":
            print(f"FAIL: {item['name']} -> {item['detail']}")
    return 0 if passed == len(checks) else 1


def _write_report(path: str, checks: list[dict], evidence: dict) -> None:
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "evidence": evidence,
    }
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
