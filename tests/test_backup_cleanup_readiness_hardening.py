import json
import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.backup_transfer import (
    build_backup_transfer_plan, execute_backup_transfer,
    execute_backup_restore_drill, build_backup_cleanup_readiness,
)


def _volume(path):
    return "D:" if path.name in {"other", "backup.verified-backup"} else "C:"


class BackupCleanupReadinessHardeningTests(unittest.TestCase):
    def _setup(self, root):
        source = root / "backup"
        other = root / "other"
        restore = root / "restore"
        source.mkdir(); other.mkdir(); restore.mkdir()
        (source / "payload.bin").write_bytes(b"critical backup payload")
        plan = build_backup_transfer_plan(
            str(source), str(other), min_free_margin_bytes=0, volume_id=_volume
        )
        receipt = execute_backup_transfer(plan, confirm=True, volume_id=_volume)
        drill = execute_backup_restore_drill(
            receipt["receipt_path"], str(restore), confirm=True, volume_id=_volume
        )
        return source, Path(receipt["target"]), Path(receipt["receipt_path"]), drill

    def test_valid_drill_matches_exact_receipt_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target, receipt, drill = self._setup(Path(tmp))
            report = build_backup_cleanup_readiness(str(receipt), drill["report_path"])
            self.assertEqual(report["status"], "PREREQUISITES_EVIDENCED_REQUIRES_SEPARATE_APPROVAL")
            self.assertTrue(report["checks"]["restore_receipt_matches"])
            self.assertTrue(report["checks"]["restore_backup_path_matches"])
            self.assertFalse(report["deletion_authorized"])
            self.assertTrue(source.exists())
            self.assertTrue(target.exists())

    def test_wrong_receipt_reference_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, receipt, drill = self._setup(Path(tmp))
            payload = json.loads(Path(drill["report_path"]).read_text(encoding="utf-8"))
            payload["receipt"] = str(Path(tmp) / "other-receipt.json")
            forged = Path(tmp) / "forged.json"
            forged.write_text(json.dumps(payload), encoding="utf-8")
            report = build_backup_cleanup_readiness(str(receipt), str(forged))
            self.assertEqual(report["status"], "NOT_READY")
            self.assertFalse(report["checks"]["restore_receipt_matches"])

    def test_wrong_backup_path_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, receipt, drill = self._setup(Path(tmp))
            payload = json.loads(Path(drill["report_path"]).read_text(encoding="utf-8"))
            payload["backup_source"] = str(Path(tmp) / "wrong")
            forged = Path(tmp) / "forged.json"
            forged.write_text(json.dumps(payload), encoding="utf-8")
            report = build_backup_cleanup_readiness(str(receipt), str(forged))
            self.assertEqual(report["status"], "NOT_READY")
            self.assertFalse(report["checks"]["restore_backup_path_matches"])

    def test_wrong_file_count_or_bytes_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, receipt, drill = self._setup(Path(tmp))
            payload = json.loads(Path(drill["report_path"]).read_text(encoding="utf-8"))
            payload["file_count"] += 1
            payload["total_bytes"] += 1
            forged = Path(tmp) / "forged.json"
            forged.write_text(json.dumps(payload), encoding="utf-8")
            report = build_backup_cleanup_readiness(str(receipt), str(forged))
            self.assertEqual(report["status"], "NOT_READY")
            self.assertFalse(report["checks"]["restore_file_count_matches"])
            self.assertFalse(report["checks"]["restore_total_bytes_matches"])

    def test_restore_directory_inside_backup_copy_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, target, receipt, drill = self._setup(Path(tmp))
            nested = target / "nested-restore"
            nested.mkdir()
            payload = json.loads(Path(drill["report_path"]).read_text(encoding="utf-8"))
            payload["restore_directory"] = str(nested)
            forged = Path(tmp) / "forged.json"
            forged.write_text(json.dumps(payload), encoding="utf-8")
            report = build_backup_cleanup_readiness(str(receipt), str(forged))
            self.assertEqual(report["status"], "NOT_READY")
            self.assertFalse(report["checks"]["restore_directory_isolated"])

    def test_report_cannot_claim_source_deletion_or_path_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, receipt, drill = self._setup(Path(tmp))
            payload = json.loads(Path(drill["report_path"]).read_text(encoding="utf-8"))
            payload["source_backup_preserved"] = False
            forged = Path(tmp) / "forged.json"
            forged.write_text(json.dumps(payload), encoding="utf-8")
            report = build_backup_cleanup_readiness(str(receipt), str(forged))
            self.assertEqual(report["status"], "NOT_READY")
            self.assertFalse(report["deletion_authorized"])


if __name__ == "__main__":
    unittest.main()
