import hashlib, json, tempfile, unittest
from pathlib import Path
from cdrivemaster.migration.cache_recovery import (
    build_cache_interruption_recovery_plan, execute_cache_interruption_recovery
)

class CacheInterruptionRecoveryTests(unittest.TestCase):
    def make_case(self, root):
        source=root/"source"; backup=root/"backup"
        source.mkdir(); backup.mkdir()
        content=b"important cache bytes"
        (backup/"a.bin").write_bytes(content)
        journal={
            "schema":"cdrivemaster.cache-cleanup-journal.v1",
            "status":"BACKUP_VERIFIED_SOURCE_NOT_YET_CLEANED",
            "source":str(source),"backup_directory":str(backup),
            "files":[{"relative_path":"a.bin","size_bytes":len(content),
                      "sha256":hashlib.sha256(content).hexdigest()}]
        }
        path=backup/"cache-cleanup-journal.json"
        path.write_text(json.dumps(journal),encoding="utf-8")
        return source,backup,path,content
    def test_preview_missing_file_without_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertTrue(plan["ready_for_recovery"])
            self.assertEqual(plan["recovery_bytes"],len(content))
            self.assertFalse((source/"a.bin").exists())
            self.assertFalse(plan["execution_enabled"])
    def test_restore_missing_file_and_keep_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            plan=build_cache_interruption_recovery_plan(journal)
            with self.assertRaises(PermissionError):
                execute_cache_interruption_recovery(plan)
            result=execute_cache_interruption_recovery(plan,confirm=True)
            self.assertEqual(result["status"],"RESTORED_AND_VERIFIED")
            self.assertEqual((source/"a.bin").read_bytes(),content)
            self.assertTrue((backup/"a.bin").exists())
    def test_existing_different_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            (source/"a.bin").write_bytes(b"user changed data")
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertFalse(plan["ready_for_recovery"])
            self.assertEqual(len(plan["conflicts"]),1)
            with self.assertRaises(RuntimeError):
                execute_cache_interruption_recovery(plan,confirm=True)
            self.assertEqual((source/"a.bin").read_bytes(),b"user changed data")
    def test_corrupt_backup_blocks_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            (backup/"a.bin").write_bytes(b"corrupt")
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertFalse(plan["ready_for_recovery"])
            self.assertTrue(plan["invalid_entries"])
    def test_path_traversal_in_journal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            data=json.loads(journal.read_text())
            data["files"][0]["relative_path"]="../outside"
            journal.write_text(json.dumps(data))
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertFalse(plan["ready_for_recovery"])
            self.assertTrue(plan["invalid_entries"])
    def test_wrong_journal_name_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            other=backup/"wrong.json"; other.write_text(journal.read_text())
            with self.assertRaises(ValueError):
                build_cache_interruption_recovery_plan(other)
    def test_duplicate_manifest_path_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            data=json.loads(journal.read_text()); data["files"].append(data["files"][0])
            journal.write_text(json.dumps(data))
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertFalse(plan["ready_for_recovery"])
            self.assertTrue(plan["invalid_entries"])
    def test_already_restored_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,backup,journal,content=self.make_case(Path(tmp))
            (source/"a.bin").write_bytes(content)
            plan=build_cache_interruption_recovery_plan(journal)
            self.assertTrue(plan["ready_for_recovery"])
            self.assertEqual(plan["missing_files"],[])
            result=execute_cache_interruption_recovery(plan,confirm=True)
            self.assertEqual(result["restored_count"],0)
            self.assertEqual((source/"a.bin").read_bytes(),content)

if __name__=="__main__": unittest.main()
