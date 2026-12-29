import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.staging import build_migration_plan, execute_staging_copy

class MigrationG48Tests(unittest.TestCase):
    def test_require_different_volume_rejects_same_volume(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"cache"; dst=root/"target"
            src.mkdir(); dst.mkdir(); (src/"a.dat").write_bytes(b"abc")
            with self.assertRaises(ValueError):
                build_migration_plan(str(src),str(dst),min_free_margin_bytes=0,require_different_volume=True)

    def test_system_roots_are_rejected(self):
        # A directory named Windows is rejected even in a temporary test tree.
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"Windows"; dst=root/"target"
            src.mkdir(); dst.mkdir()
            with self.assertRaises(ValueError):
                build_migration_plan(str(src),str(dst),min_free_margin_bytes=0)

    def test_bounded_inventory_refuses_partial_manifest_for_execution(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"cache"; dst=root/"target"
            src.mkdir(); dst.mkdir()
            (src/"a").write_bytes(b"a"); (src/"b").write_bytes(b"b")
            plan=build_migration_plan(
                str(src),str(dst),min_free_margin_bytes=0,max_files=1
            )
            self.assertTrue(plan["rejected"])
            with self.assertRaises(RuntimeError):
                execute_staging_copy(plan,confirm=True)

    def test_stage_keeps_source_and_reports_no_activation(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"cache"; dst=root/"target"
            src.mkdir(); dst.mkdir(); (src/"file.bin").write_bytes(b"important")
            plan=build_migration_plan(str(src),str(dst),min_free_margin_bytes=0)
            result=execute_staging_copy(plan,confirm=True)
            self.assertEqual(result["status"],"STAGED_AND_VERIFIED")
            self.assertTrue((src/"file.bin").exists())
            self.assertFalse(result["junction_created"])
            self.assertFalse(result["source_deleted"])

if __name__=="__main__": unittest.main()
