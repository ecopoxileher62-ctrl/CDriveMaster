import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.backup_transfer import build_backup_transfer_plan, execute_backup_transfer


def fake_volume(path):
    return "C:" if path.name == "backup" else "D:"


class BackupTransferTests(unittest.TestCase):
    def test_plan_is_read_only_and_requires_different_volume(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); source = root/"backup"; target = root/"other"
            source.mkdir(); target.mkdir(); (source/"x.bin").write_bytes(b"important")
            with self.assertRaises(ValueError):
                build_backup_transfer_plan(str(source), str(target), min_free_margin_bytes=0,
                                           volume_id=lambda p: "same-volume")

    def test_copy_and_verify_never_deletes_source(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); source = root/"backup"; target = root/"other"
            source.mkdir(); target.mkdir()
            data = b"backup-data" * 100
            (source/"nested").mkdir()
            (source/"nested"/"x.bin").write_bytes(data)
            plan = build_backup_transfer_plan(str(source), str(target), min_free_margin_bytes=0,
                                              volume_id=fake_volume)
            result = execute_backup_transfer(plan, confirm=True, volume_id=fake_volume)
            self.assertEqual(result["status"], "BACKUP_COPIED_AND_VERIFIED_SOURCE_RETAINED")
            self.assertTrue((source/"nested"/"x.bin").exists())
            self.assertTrue((Path(result["target"])/"nested"/"x.bin").exists())
            self.assertFalse(result["source_deleted"])

    def test_confirmation_required(self):
        with self.assertRaises(PermissionError):
            execute_backup_transfer({}, confirm=False)

    def test_plan_drift_blocks_transfer(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); source = root/"backup"; target = root/"other"
            source.mkdir(); target.mkdir(); (source/"x.bin").write_bytes(b"one")
            plan = build_backup_transfer_plan(str(source), str(target), min_free_margin_bytes=0,
                                              volume_id=fake_volume)
            (source/"x.bin").write_bytes(b"changed")
            with self.assertRaises(RuntimeError):
                execute_backup_transfer(plan, confirm=True, volume_id=fake_volume)

    def test_rejected_symlink_blocks_transfer(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); source = root/"backup"; target = root/"other"
            source.mkdir(); target.mkdir(); external = root/"external"
            external.write_text("x")
            try:
                (source/"link").symlink_to(external)
            except OSError:
                self.skipTest("symlinks unavailable")
            plan = build_backup_transfer_plan(str(source), str(target), min_free_margin_bytes=0,
                                              volume_id=fake_volume)
            self.assertTrue(plan["rejected"])
            with self.assertRaises(RuntimeError):
                execute_backup_transfer(plan, confirm=True, volume_id=fake_volume)


if __name__ == "__main__":
    unittest.main()
