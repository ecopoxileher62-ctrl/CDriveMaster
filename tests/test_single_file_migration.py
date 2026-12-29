import hashlib, os, tempfile, unittest
from pathlib import Path
from cdrivemaster.migration.single_file import (
    build_single_file_migration_plan, execute_single_file_staging_copy
)

class SingleFileMigrationTests(unittest.TestCase):
    def setup_paths(self, root):
        src=root/"source"; dst=root/"destination"
        src.mkdir(); dst.mkdir()
        file=src/"large.bin"; file.write_bytes(b"large user data"*100)
        return file,dst
    def test_plan_is_read_only_and_cross_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            plan=build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:True)
            self.assertTrue(file.exists())
            self.assertFalse((dst/file.name).exists())
            self.assertTrue(plan["different_volume"])
            self.assertFalse(plan["source_delete_enabled"])
    def test_same_volume_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            with self.assertRaises(ValueError):
                build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:False)
    def test_copy_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            plan=build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:True)
            with self.assertRaises(PermissionError):
                execute_single_file_staging_copy(plan,volume_checker=lambda *_:True)
    def test_copy_and_hash_verify_preserves_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            original=file.read_bytes()
            plan=build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:True)
            result=execute_single_file_staging_copy(plan,confirm=True,volume_checker=lambda *_:True)
            self.assertEqual(result["status"],"COPIED_AND_VERIFIED")
            self.assertEqual((dst/file.name).read_bytes(),original)
            self.assertTrue(file.exists())
            self.assertFalse(result["source_deleted"])
    def test_existing_destination_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            target=dst/file.name; target.write_bytes(b"keep")
            plan=build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:True)
            with self.assertRaises(FileExistsError):
                execute_single_file_staging_copy(plan,confirm=True,volume_checker=lambda *_:True)
            self.assertEqual(target.read_bytes(),b"keep")
    def test_plan_drift_blocks_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp))
            plan=build_single_file_migration_plan(file,dst,margin_bytes=0,volume_checker=lambda *_:True)
            file.write_bytes(b"changed after preflight")
            with self.assertRaises(RuntimeError):
                execute_single_file_staging_copy(plan,confirm=True,volume_checker=lambda *_:True)
    def test_source_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            file,dst=self.setup_paths(Path(tmp)); link=file.parent/"alias.bin"
            try: link.symlink_to(file)
            except OSError: self.skipTest("symlink unavailable")
            with self.assertRaises(ValueError):
                build_single_file_migration_plan(link,dst,margin_bytes=0,volume_checker=lambda *_:True)
    def test_bad_plan_schema_rejected(self):
        with self.assertRaises(ValueError):
            execute_single_file_staging_copy({"schema":"bad"},confirm=True)

if __name__=="__main__": unittest.main()
