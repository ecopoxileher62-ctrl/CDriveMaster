import json
import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.backup_transfer import (
    build_backup_transfer_plan, execute_backup_transfer,
    verify_backup_transfer_receipt, execute_backup_restore_drill,
    build_backup_cleanup_readiness,
)

def volume(path):
    return "D:" if path.name in {"other", "backup.verified-backup"} else "C:"

class BackupRestoreDrillTests(unittest.TestCase):
    def _setup(self, root):
        source = root/"backup"; target = root/"other"; restore_parent = root/"restore"
        source.mkdir(); target.mkdir(); restore_parent.mkdir()
        (source/"nested").mkdir()
        (source/"nested"/"data.bin").write_bytes(b"valuable-data"*1024)
        plan = build_backup_transfer_plan(str(source), str(target), min_free_margin_bytes=0,
                                          volume_id=volume)
        receipt = execute_backup_transfer(plan, confirm=True, volume_id=volume)
        return source, Path(receipt["target"]), Path(receipt["receipt_path"]), restore_parent

    def test_receipt_can_be_reverified_read_only(self):
        with tempfile.TemporaryDirectory() as t:
            source, target, receipt, _ = self._setup(Path(t))
            result = verify_backup_transfer_receipt(str(receipt))
            self.assertEqual(result["status"], "BACKUP_RECEIPT_REVERIFIED")
            self.assertTrue((source/"nested"/"data.bin").exists())
            self.assertTrue((target/"nested"/"data.bin").exists())
            self.assertFalse(result["deletion_authorized"])

    def test_restore_drill_copies_to_new_location_and_verifies(self):
        with tempfile.TemporaryDirectory() as t:
            source, target, receipt, parent = self._setup(Path(t))
            with self.assertRaises(PermissionError):
                execute_backup_restore_drill(str(receipt), str(parent), confirm=False, volume_id=volume)
            result = execute_backup_restore_drill(str(receipt), str(parent), confirm=True, volume_id=volume)
            self.assertEqual(result["status"], "RESTORE_DRILL_VERIFIED")
            self.assertTrue((Path(result["restore_directory"])/"nested"/"data.bin").exists())
            self.assertTrue((source/"nested"/"data.bin").exists())
            self.assertTrue((target/"nested"/"data.bin").exists())
            self.assertFalse(result["deletion_authorized"])

    def test_tampered_backup_is_detected(self):
        with tempfile.TemporaryDirectory() as t:
            _, target, receipt, _ = self._setup(Path(t))
            (target/"nested"/"data.bin").write_bytes(b"tampered")
            with self.assertRaises(RuntimeError):
                verify_backup_transfer_receipt(str(receipt))

    def test_readiness_never_deletes_and_requires_drill_report(self):
        with tempfile.TemporaryDirectory() as t:
            source, target, receipt, parent = self._setup(Path(t))
            initial = build_backup_cleanup_readiness(str(receipt))
            self.assertEqual(initial["status"], "NOT_READY")
            drill = execute_backup_restore_drill(str(receipt), str(parent), confirm=True, volume_id=volume)
            report = Path(drill["report_path"])
            ready = build_backup_cleanup_readiness(str(receipt), str(report))
            self.assertEqual(ready["status"], "PREREQUISITES_EVIDENCED_REQUIRES_SEPARATE_APPROVAL")
            self.assertFalse(ready["cleanup_executed"])
            self.assertFalse(ready["deletion_authorized"])
            self.assertTrue((source/"nested"/"data.bin").exists())
            self.assertTrue((target/"nested"/"data.bin").exists())

    def test_readiness_rejects_invalid_drill_report(self):
        with tempfile.TemporaryDirectory() as t:
            _, _, receipt, _ = self._setup(Path(t))
            bad = Path(t)/"bad.json"
            bad.write_text(json.dumps({"schema":"cdrivemaster.backup-restore-drill.v1",
                                       "status":"RESTORE_DRILL_VERIFIED",
                                       "all_files_hash_verified":False}), encoding="utf-8")
            result = build_backup_cleanup_readiness(str(receipt), str(bad))
            self.assertEqual(result["status"], "NOT_READY")

if __name__ == "__main__":
    unittest.main()
