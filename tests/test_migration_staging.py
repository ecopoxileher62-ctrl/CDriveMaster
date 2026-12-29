import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.staging import build_migration_plan, execute_staging_copy

class MigrationStagingTests(unittest.TestCase):
    def test_plan_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"
            dst = root / "target"
            src.mkdir(); dst.mkdir()
            (src / "a.txt").write_text("hello")
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            self.assertEqual(plan["file_count"], 1)
            self.assertTrue((src / "a.txt").exists())
            self.assertFalse((dst / plan["target_name"]).exists())
            self.assertFalse(plan["link_enabled"])

    def test_copy_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; dst = root / "target"
            src.mkdir(); dst.mkdir()
            (src / "nested").mkdir()
            (src / "nested" / "data.bin").write_bytes(b"data" * 100)
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            with self.assertRaises(PermissionError):
                execute_staging_copy(plan)
            result = execute_staging_copy(plan, confirm=True)
            self.assertEqual(result["status"], "STAGED_AND_VERIFIED")
            self.assertTrue((src / "nested" / "data.bin").exists())
            self.assertEqual(
                (Path(result["staging_directory"]) / "nested" / "data.bin").read_bytes(),
                (src / "nested" / "data.bin").read_bytes()
            )
            self.assertFalse(result["junction_created"])
            self.assertFalse(result["source_deleted"])

    def test_reject_target_inside_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; src.mkdir()
            nested = src / "target"; nested.mkdir()
            with self.assertRaises(ValueError):
                build_migration_plan(str(src), str(nested), min_free_margin_bytes=0)

    def test_plan_drift_prevents_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; dst = root / "target"
            src.mkdir(); dst.mkdir()
            f = src / "a.txt"; f.write_text("before")
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            f.write_text("changed after plan")
            with self.assertRaises(RuntimeError):
                execute_staging_copy(plan, confirm=True)
            self.assertTrue(f.exists())


    def test_target_name_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; dst = root / "target"
            src.mkdir(); dst.mkdir()
            (src / "a.txt").write_text("hello")
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            plan["target_name"] = "../outside"
            with self.assertRaises(ValueError):
                execute_staging_copy(plan, confirm=True)

    def test_tampered_manifest_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; dst = root / "target"
            src.mkdir(); dst.mkdir()
            (src / "a.txt").write_text("hello")
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            plan["manifest"][0]["relative_path"] = "../escape.txt"
            with self.assertRaises(RuntimeError):
                execute_staging_copy(plan, confirm=True)
            self.assertFalse((root / "escape.txt").exists())

    def test_execution_rechecks_target_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "source"; dst = root / "target"
            src.mkdir(); dst.mkdir()
            (src / "a.txt").write_text("hello")
            plan = build_migration_plan(str(src), str(dst), min_free_margin_bytes=0)
            plan["total_bytes"] = 10**30
            with self.assertRaises(OSError):
                execute_staging_copy(plan, confirm=True)
            self.assertTrue((src / "a.txt").exists())

if __name__ == "__main__":
    unittest.main()
