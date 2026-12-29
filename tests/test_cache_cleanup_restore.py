import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cdrivemaster.migration.cache_cleanup import (
    build_cache_cleanup_plan, execute_cache_cleanup, restore_cache_cleanup_backup
)


def _volume(path):
    return "C:" if path.name == "Cache" else "D:"


def _process(_):
    return {"safe_to_switch": True, "status": "NO_MATCHING_PROCESS", "processes": []}


class CacheCleanupRestoreTests(unittest.TestCase):
    def _run_cleanup(self, root):
        source = root / "Cache"
        target = root / "BackupRoot"
        source.mkdir()
        target.mkdir()
        (source / "one.bin").write_bytes(b"browser-cache-data")
        (source / "sub").mkdir()
        (source / "sub" / "two.bin").write_bytes(b"adobe-cache-data")
        plan = build_cache_cleanup_plan(
            {"application": "Chrome", "category": "browser_rebuildable_cache",
             "path": str(source), "migration_candidate": True},
            str(target), process_check=_process, volume_id=_volume, min_free_margin_bytes=0
        )
        with patch("cdrivemaster.migration.cache_cleanup.IS_WINDOWS", True):
            result = execute_cache_cleanup(plan, process_check=_process, confirm=True, volume_id=_volume)
        self.assertEqual(result["status"], "CACHE_EVACUATED_BACKUP_RETAINED")
        return source, Path(result["backup_directory"]), Path(result["journal"]), result

    def test_restore_recovers_missing_files_and_retains_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, backup, journal, _ = self._run_cleanup(Path(tmp))
            self.assertFalse((source / "one.bin").exists())
            result = restore_cache_cleanup_backup(str(journal), confirm=True)
            self.assertEqual(result["status"], "RESTORED")
            self.assertEqual(result["restored_file_count"], 2)
            self.assertEqual((source / "one.bin").read_bytes(), b"browser-cache-data")
            self.assertEqual((source / "sub" / "two.bin").read_bytes(), b"adobe-cache-data")
            self.assertTrue(backup.exists())
            self.assertTrue(journal.exists())

    def test_restore_never_overwrites_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, _, journal, _ = self._run_cleanup(Path(tmp))
            (source / "one.bin").write_bytes(b"new-user-data")
            result = restore_cache_cleanup_backup(str(journal), confirm=True)
            self.assertEqual(result["status"], "PARTIAL")
            self.assertEqual((source / "one.bin").read_bytes(), b"new-user-data")
            self.assertEqual(result["conflict_count"], 1)
            self.assertEqual(result["restored_file_count"], 1)

    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, journal, _ = self._run_cleanup(Path(tmp))
            with self.assertRaises(PermissionError):
                restore_cache_cleanup_backup(str(journal), confirm=False)

    def test_modified_backup_file_blocks_that_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, backup, journal, _ = self._run_cleanup(Path(tmp))
            (backup / "one.bin").write_bytes(b"tampered")
            result = restore_cache_cleanup_backup(str(journal), confirm=True)
            self.assertEqual(result["status"], "PARTIAL")
            self.assertFalse((source / "one.bin").exists())
            self.assertEqual(result["failure_count"], 1)

    def test_invalid_journal_status_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, journal, _ = self._run_cleanup(Path(tmp))
            data = json.loads(journal.read_text(encoding="utf-8"))
            data["status"] = "BACKUP_VERIFIED_SOURCE_NOT_YET_CLEANED"
            journal.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(RuntimeError):
                restore_cache_cleanup_backup(str(journal), confirm=True)

if __name__ == "__main__":
    unittest.main()
