import os
from unittest.mock import patch
from cdrivemaster.migration.profiles import discover_migration_profiles, design_inventory
from cdrivemaster.analysis.temp_cleaner import protected_design_file
from cdrivemaster.scanner import DriveScanner


def test_design(tmp_path):
    web = tmp_path / "SketchUp/SketchUp 2025/WebCache-128/Default"
    for d in (web/"Cache", web/"Cookies", tmp_path/"Adobe/CameraRaw/Cache", tmp_path/"Adobe/CameraRaw/Settings"):
        d.mkdir(parents=True)
    (tmp_path/"Photoshop Temp123").write_bytes(b"test")
    report = design_inventory(discover_migration_profiles(tmp_path, {"APPDATA":str(tmp_path),"LOCALAPPDATA":str(tmp_path)}), [tmp_path])
    assert report["candidate_count"] == 2 and report["scratch_bytes"] == 4
    assert protected_design_file(tmp_path/"Photoshop Temp123")
    assert protected_design_file(tmp_path/"project.skb")


def test_invalid_time(tmp_path):
    from types import SimpleNamespace
    scan = DriveScanner(str(tmp_path))
    scan._add_file(tmp_path/"old.dat", SimpleNamespace(st_size=12, st_mtime=-1e30, st_ino=1, st_dev=1))
    assert scan.file_count == 1 and scan._largest_heap[0][2]["modified_at"] is None


def test_scan_render(tmp_path):
    if os.name != "nt":
        return
    import tkinter as tk
    from cdrivemaster import gui
    (tmp_path/"sample.dat").write_bytes(b"test")
    root = tk.Tk()
    root.withdraw()
    try:
        app = gui.CDriveMasterApp(root)
        with patch.object(gui, "analyze_directories", side_effect=OSError(22, "Invalid argument")):
            report = gui.build_readonly_analysis(str(tmp_path))
        assert report["analysis_warnings"] and report["scan"]["totals"]["file_count"] == 1
        app._load_analysis(report)
    finally:
        root.destroy()
