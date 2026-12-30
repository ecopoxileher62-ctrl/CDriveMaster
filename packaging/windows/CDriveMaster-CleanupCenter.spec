# -*- mode: python ; coding: utf-8 -*-
# Windows x64 onedir build. Build only on Windows with matching Python architecture.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent.parent
hidden = collect_submodules("cdrivemaster")

a = Analysis(
    [str(ROOT / "src/cdrivemaster/cleaner_entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "unittest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="CDriveMaster-CleanupCenter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    manifest=str(Path(SPECPATH) / "cdm_windows.manifest"),
    version=str(Path(SPECPATH) / "version_info_cleanupcenter.txt"),
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False,
    upx=False,
    name="CDriveMaster-CleanupCenter",
)
