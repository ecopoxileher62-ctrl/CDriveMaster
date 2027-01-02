import os
import time
from pathlib import Path
from cdrivemaster.migration import su_temp, cache_cleanup as cache


def test_session_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "SketchUp/SketchUp 2025/SketchUp/working/SKETCHUP"
    folder.mkdir(parents=True)
    target = tmp_path / "backup"
    target.mkdir()
    for name in ["old.tmp", "new.tmp", "work.skp", "work.skb", "AutoSave.tmp",
                 "RecoveredFiles/copy.tmp", "model.tmp", "material.jpg"]:
        path = folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"SketchUp Model" if name == "model.tmp" else b"123")
        if name != "new.tmp":
            os.utime(path, (time.time()-200000,)*2)
    candidate, = su_temp.candidates()
    assert candidate["session_bytes"] == 3
    monkeypatch.setattr(su_temp, "check_source", lambda p: None)
    def volume(p):
        return 1 if Path(p) == folder else 2
    def check(p):
        return {"safe_to_switch": True}
    plan = cache.build_cache_cleanup_plan(candidate, str(target), check, volume)
    assert plan["file_count"] == 1
    if os.name != "nt":
        return  # only inventory and planning are supported outside Windows
    result = cache.execute_cache_cleanup(plan, check, True, volume)
    assert not (folder/"old.tmp").exists()
    assert len(list(folder.rglob("*.tmp"))) == 4
    assert (folder/"work.skp").exists() and (folder/"work.skb").exists()
    cache.restore_cache_cleanup_backup(result["journal"], confirm=True)
    assert (folder/"old.tmp").read_bytes() == b"123"


def test_both_scan_entries(tmp_path, monkeypatch):
    import queue
    from types import SimpleNamespace
    from cdrivemaster.cleaner_center import CacheCleanupCenter
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("TEMP", str(tmp_path/"Temp"))
    monkeypatch.setenv("TMP", str(tmp_path/"Temp"))
    folder = tmp_path/"Temp/SKETCHUP/cache"
    folder.mkdir(parents=True)
    (folder/"fresh.tmp").write_bytes(b"new")
    (folder/"saved.skp").write_bytes(b"keep")
    for design in (False, True):
        obj = SimpleNamespace(design=design, events=queue.Queue())
        CacheCleanupCenter._scan_worker(obj)
        kind, data = obj.events.get()
        assert kind == "scan", data
        row = next(r for r in data["candidates"] if r["path"] == str(folder))
        assert row["recent_count"] == 1 and row["session_bytes"] == 3
        assert data["su_notes"]
