import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from cdrivemaster.migration.cache_cleanup import build_cache_cleanup_plan, execute_cache_cleanup


def process_free(_):
    return {"safe_to_switch": True, "status": "NO_MATCHING_PROCESS", "processes": []}

def volumes(path):
    return "C:" if path.name == "Cache" or "Cache" in path.parts else "D:"

class CacheCleanupTests(unittest.TestCase):
    def fixture(self, root):
        cache=root/"Cache"; backup=root/"BackupRoot"
        cache.mkdir(); backup.mkdir()
        (cache/"sub").mkdir()
        (cache/"a.bin").write_bytes(b"cache-bytes"*100)
        (cache/"sub"/"b.bin").write_bytes(b"more-cache"*80)
        candidate={"application":"Test Browser Cache","category":"browser_rebuildable_cache",
                   "path":str(cache),"migration_candidate":True}
        return cache,backup,candidate

    def test_plan_is_read_only_and_requires_other_volume(self):
        with tempfile.TemporaryDirectory() as t:
            cache,backup,candidate=self.fixture(Path(t))
            with self.assertRaises(ValueError):
                build_cache_cleanup_plan(candidate,str(backup),process_check=process_free,
                                         volume_id=lambda _:"same")
            self.assertTrue((cache/"a.bin").exists())

    def test_execute_backs_up_then_frees_source_files(self):
        with tempfile.TemporaryDirectory() as t:
            cache,backup,candidate=self.fixture(Path(t))
            def vol(p): return "C:" if p == cache else "D:"
            plan=build_cache_cleanup_plan(candidate,str(backup),process_check=process_free,
                                          volume_id=vol,min_free_margin_bytes=0)
            with patch("cdrivemaster.migration.cache_cleanup.IS_WINDOWS", True):
                result=execute_cache_cleanup(plan,process_check=process_free,confirm=True,volume_id=vol)
            self.assertEqual(result["status"],"CACHE_EVACUATED_BACKUP_RETAINED")
            self.assertFalse((cache/"a.bin").exists())
            self.assertTrue((Path(result["backup_directory"])/"a.bin").exists())
            self.assertTrue(result["backup_verified"])
            self.assertTrue(Path(result["journal"]).is_file())
            import json
            journal=json.loads(Path(result["journal"]).read_text(encoding="utf-8"))
            self.assertEqual(journal["status"],"SOURCE_CACHE_FILES_REMOVED_BACKUP_RETAINED")

    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as t:
            _,backup,candidate=self.fixture(Path(t))
            plan=build_cache_cleanup_plan(candidate,str(backup),process_check=process_free,
                                          volume_id=lambda p:"C:" if p.name=="Cache" else "D:",
                                          min_free_margin_bytes=0)
            with self.assertRaises(PermissionError):
                execute_cache_cleanup(plan,process_check=process_free,confirm=False,
                                      volume_id=lambda p:"C:" if p.name=="Cache" else "D:")

    def test_missing_or_busy_process_check_fails_closed(self):
        with tempfile.TemporaryDirectory() as t:
            _,backup,candidate=self.fixture(Path(t))
            with self.assertRaises(RuntimeError):
                build_cache_cleanup_plan(candidate,str(backup),process_check=None,
                                         volume_id=lambda p:"C:" if p.name=="Cache" else "D:")
            with self.assertRaises(RuntimeError):
                build_cache_cleanup_plan(candidate,str(backup),process_check=lambda _: {"safe_to_switch":False},
                                         volume_id=lambda p:"C:" if p.name=="Cache" else "D:")

    def test_non_windows_execution_is_blocked(self):
        import cdrivemaster.migration.cache_cleanup as mod
        if mod.IS_WINDOWS:
            self.skipTest("Windows platform")
        with self.assertRaises(OSError):
            execute_cache_cleanup({"schema":"cdrivemaster.cache-cleanup-plan.v1"},
                                  process_check=process_free, confirm=True)

    def test_unknown_category_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            cache,backup,candidate=self.fixture(Path(t))
            candidate["category"]="user_profile"
            with self.assertRaises(ValueError):
                build_cache_cleanup_plan(candidate,str(backup),process_check=process_free)

    def test_plan_drift_blocks_execution(self):
        with tempfile.TemporaryDirectory() as t:
            cache,backup,candidate=self.fixture(Path(t))
            vol=lambda p:"C:" if p.name=="Cache" else "D:"
            plan=build_cache_cleanup_plan(candidate,str(backup),process_check=process_free,
                                          volume_id=vol,min_free_margin_bytes=0)
            (cache/"a.bin").write_bytes(b"changed")
            with patch("cdrivemaster.migration.cache_cleanup.IS_WINDOWS", True):
                with self.assertRaises(RuntimeError):
                    execute_cache_cleanup(plan,process_check=process_free,confirm=True,volume_id=vol)

    def test_reparse_point_rejects_whole_plan(self):
        with tempfile.TemporaryDirectory() as t:
            cache,backup,candidate=self.fixture(Path(t))
            outside=Path(t)/"outside"; outside.write_text("x")
            try: (cache/"link").symlink_to(outside)
            except OSError: self.skipTest("symlink unavailable")
            with self.assertRaises(RuntimeError):
                build_cache_cleanup_plan(candidate,str(backup),process_check=process_free,
                    volume_id=lambda p:"C:" if p.name=="Cache" else "D:",min_free_margin_bytes=0)

if __name__=="__main__": unittest.main()
