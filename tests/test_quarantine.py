import tempfile
import unittest
from pathlib import Path
from cdrivemaster.cleaning.transaction import (
    build_quarantine_plan, execute_quarantine_plan, restore_quarantined_files
)

class QuarantineTests(unittest.TestCase):
    def test_plan_does_not_move_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "Temp"
            source_dir.mkdir()
            f = source_dir / "old.tmp"
            f.write_bytes(b"temporary")
            q = root / "Quarantine"
            plan = build_quarantine_plan(
                [{"path": str(f), "rule_id": "TEMP-USER-001", "category": "temp"}],
                [str(source_dir)], str(q)
            )
            self.assertEqual(len(plan["items"]), 1)
            self.assertTrue(f.exists())
            self.assertFalse(q.exists())

    def test_execute_requires_confirmation_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "Temp"
            source_dir.mkdir()
            f = source_dir / "old.tmp"
            f.write_bytes(b"temporary-data")
            q = root / "Quarantine"
            plan = build_quarantine_plan(
                [{"path": str(f), "rule_id": "TEMP-USER-001"}],
                [str(source_dir)], str(q)
            )
            with self.assertRaises(PermissionError):
                execute_quarantine_plan(plan)
            result = execute_quarantine_plan(plan, confirm=True)
            self.assertEqual(result["status"], "COMPLETED")
            self.assertFalse(f.exists())
            self.assertTrue(Path(result["moved"][0]["quarantined"]).exists())
            restore = restore_quarantined_files(result["moved"], confirm=True)
            self.assertEqual(len(restore["restored"]), 1)
            self.assertEqual(f.read_bytes(), b"temporary-data")

    def test_reject_outside_approved_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            approved = root / "Temp"
            approved.mkdir()
            other = root / "other.tmp"
            other.write_text("x")
            plan = build_quarantine_plan(
                [{"path": str(other), "rule_id": "TEMP-USER-001"}],
                [str(approved)], str(root / "Q")
            )
            self.assertEqual(len(plan["items"]), 0)
            self.assertEqual(len(plan["rejected"]), 1)

    def test_no_overwrite_on_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "a"
            q = root / "q"
            q.write_text("quarantined")
            src.write_text("new")
            result = restore_quarantined_files(
                [{"source": str(src), "quarantined": str(q)}], confirm=True
            )
            self.assertEqual(len(result["failed"]), 1)
            self.assertTrue(q.exists())
            self.assertEqual(src.read_text(), "new")

if __name__ == "__main__":
    unittest.main()
