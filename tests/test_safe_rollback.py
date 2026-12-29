import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.safe_rollback import (
    prepare_safe_rollback, execute_rollback_copy, commit_safe_rollback
)

class SafeRollbackTests(unittest.TestCase):
    def _fixture(self, root):
        target = root / "target"
        backup = root / "source.CDM-Original"
        link = root / "source"
        target.mkdir(); backup.mkdir()
        (target / "a.txt").write_text("latest-data")
        (backup / "a.txt").write_text("old-data")
        link.symlink_to(target, target_is_directory=True)
        return target, backup, link

    def test_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as t:
            target, backup, link = self._fixture(Path(t))
            with self.assertRaises(PermissionError):
                prepare_safe_rollback({
                    "status":"ACTIVATED_BACKUP_RETAINED",
                    "source_link":str(link),"target":str(target),"original_backup":str(backup)
                })

    def test_plan_and_copy_preserve_live_link_and_backup(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            target, backup, link = self._fixture(root)
            activation={
                "status":"ACTIVATED_BACKUP_RETAINED",
                "source_link":str(link),"target":str(target),"original_backup":str(backup)
            }
            plan=prepare_safe_rollback(activation,process_check=lambda _: {"safe_to_switch": True},confirm=True)
            result=execute_rollback_copy(plan,process_check=lambda _: {"safe_to_switch": True},confirm=True)
            self.assertEqual(result["status"],"ROLLBACK_COPY_VERIFIED")
            self.assertTrue(link.is_symlink())
            self.assertEqual((backup/"a.txt").read_text(),"old-data")
            self.assertEqual((Path(result["rollback_directory"])/"a.txt").read_text(),"latest-data")

    def test_plan_drift_refuses_copy(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            target, backup, link=self._fixture(root)
            activation={"status":"ACTIVATED_BACKUP_RETAINED","source_link":str(link),
                        "target":str(target),"original_backup":str(backup)}
            plan=prepare_safe_rollback(activation,process_check=lambda _: {"safe_to_switch": True},confirm=True)
            (target/"a.txt").write_text("changed-after-plan")
            with self.assertRaises(RuntimeError):
                execute_rollback_copy(plan,process_check=lambda _: {"safe_to_switch": True},confirm=True)
            self.assertTrue(link.is_symlink())
            self.assertEqual((backup/"a.txt").read_text(),"old-data")

    def test_commit_requires_confirmation(self):
        with self.assertRaises(PermissionError):
            commit_safe_rollback({},confirm=False)

if __name__ == "__main__":
    unittest.main()
