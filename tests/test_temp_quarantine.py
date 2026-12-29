import os
import tempfile
import unittest
from pathlib import Path

from cdrivemaster.analysis.temp_cleaner import preview_stale_temp_files
from cdrivemaster.analysis.temp_quarantine import (
    quarantine_stale_temp_files, restore_stale_temp_quarantine, CONFIRM_TOKEN
)


class TempQuarantineTests(unittest.TestCase):
    def _fixture(self, tmp):
        source = Path(tmp) / "Temp"
        source.mkdir()
        old = source / "old.tmp"
        old.write_bytes(b"stale-content")
        recent = source / "recent.tmp"
        recent.write_bytes(b"recent-content")
        now = 1_800_000_000
        os.utime(old, (now - 30*86400, now - 30*86400))
        os.utime(recent, (now - 1*86400, now - 1*86400))
        preview = preview_stale_temp_files(
            {"path": str(source), "kind": "USER_TEMP", "label": "User Temp"},
            min_age_days=7, now=now
        )
        return source, old, recent, preview, now

    def test_quarantine_old_file_only_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, old, recent, preview, now = self._fixture(tmp)
            quarantine = Path(tmp) / "Quarantine" / "Temp"
            result = quarantine_stale_temp_files(preview, quarantine, CONFIRM_TOKEN, now=now)
            self.assertEqual(result["moved_file_count"], 1)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists())
            self.assertEqual(result["actual_free_space_delta_bytes"], 0)
            restored = restore_stale_temp_quarantine(
                result["manifest_path"], "RESTORE_STALE_TEMP_FILES"
            )
            self.assertEqual(restored["restored_file_count"], 1)
            self.assertTrue(old.exists())
            self.assertTrue(recent.exists())

    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, preview, now = self._fixture(tmp)
            with self.assertRaises(PermissionError):
                quarantine_stale_temp_files(preview, Path(tmp)/"Q", now=now)

    def test_errors_or_truncation_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, _, preview, now = self._fixture(tmp)
            preview["errors"] = 1
            with self.assertRaises(RuntimeError):
                quarantine_stale_temp_files(preview, Path(tmp)/"Q", CONFIRM_TOKEN, now=now)

    def test_refuses_quarantine_inside_temp_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, _, _, preview, now = self._fixture(tmp)
            with self.assertRaises(ValueError):
                quarantine_stale_temp_files(preview, source/"nested", CONFIRM_TOKEN, now=now)

    def test_refuses_changed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, old, recent, preview, now = self._fixture(tmp)
            old.write_bytes(b"changed-size-and-content")
            result = quarantine_stale_temp_files(preview, Path(tmp)/"Q", CONFIRM_TOKEN, now=now)
            self.assertEqual(result["moved_file_count"], 0)
            self.assertTrue(old.exists())

    def test_restore_does_not_overwrite_new_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, old, recent, preview, now = self._fixture(tmp)
            result = quarantine_stale_temp_files(preview, Path(tmp)/"Q", CONFIRM_TOKEN, now=now)
            old.write_text("new data")
            restored = restore_stale_temp_quarantine(result["manifest_path"], "RESTORE_STALE_TEMP_FILES")
            self.assertEqual(restored["restored_file_count"], 0)
            self.assertEqual(len(restored["conflicts"]), 1)
            self.assertEqual(old.read_text(), "new data")


    def test_manifest_records_sha256_and_restore_verifies_content(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            source, old, recent, preview, now = self._fixture(tmp)
            expected = hashlib.sha256(old.read_bytes()).hexdigest()
            result = quarantine_stale_temp_files(preview, Path(tmp)/"Q", CONFIRM_TOKEN, now=now)
            import json
            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["moved_files"][0]["sha256"], expected)
            restored = restore_stale_temp_quarantine(
                result["manifest_path"], "RESTORE_STALE_TEMP_FILES"
            )
            self.assertEqual(restored["restored_file_count"], 1)
            self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(), expected)

    def test_tampered_quarantine_file_is_not_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, old, recent, preview, now = self._fixture(tmp)
            result = quarantine_stale_temp_files(preview, Path(tmp)/"Q", CONFIRM_TOKEN, now=now)
            import json
            manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
            stored = Path(manifest["moved_files"][0]["quarantined_path"])
            stored.write_bytes(b"tampered")
            restored = restore_stale_temp_quarantine(
                result["manifest_path"], "RESTORE_STALE_TEMP_FILES"
            )
            self.assertEqual(restored["restored_file_count"], 0)
            self.assertEqual(len(restored["failures"]), 1)
            self.assertFalse(old.exists())
            self.assertTrue(stored.exists())

    def test_rejects_invalid_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                quarantine_stale_temp_files({}, Path(tmp)/"Q", CONFIRM_TOKEN)

if __name__ == "__main__":
    unittest.main()
