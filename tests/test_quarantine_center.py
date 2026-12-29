import json
import tempfile
import unittest
from pathlib import Path
from cdrivemaster.cleaning.transaction import (
    build_quarantine_plan, execute_quarantine_plan, restore_quarantined_files,
    load_quarantine_manifest, CONFIRM_TOKEN
)

class QuarantineCenterTests(unittest.TestCase):
    def fixture(self, base):
        src=base/"Temp"
        src.mkdir()
        f=src/"old.tmp"
        f.write_bytes(b"cache-payload")
        q=base/"Quarantine"
        plan=build_quarantine_plan(
            [{"path":str(f),"rule_id":"TEMP-USER-001","category":"temp"}],
            [str(src)],str(q)
        )
        return src,f,q,plan

    def test_plan_binds_approved_roots_and_never_claims_space_reclaimed(self):
        with tempfile.TemporaryDirectory() as t:
            _,f,q,plan=self.fixture(Path(t))
            self.assertEqual(len(plan["items"]),1)
            self.assertEqual(plan["approved_roots"],[str(f.parent.resolve())])
            self.assertFalse(q.exists())
            self.assertIn("不会增加",plan["notice"])

    def test_requires_explicit_token(self):
        with tempfile.TemporaryDirectory() as t:
            _,_,_,plan=self.fixture(Path(t))
            with self.assertRaises(PermissionError):
                execute_quarantine_plan(plan,confirm="yes")

    def test_execute_writes_manifest_and_restore(self):
        with tempfile.TemporaryDirectory() as t:
            _,f,q,plan=self.fixture(Path(t))
            result=execute_quarantine_plan(plan,confirm=CONFIRM_TOKEN)
            self.assertEqual(result["status"],"COMPLETED")
            self.assertFalse(f.exists())
            self.assertTrue(Path(result["moved"][0]["quarantined"]).exists())
            self.assertEqual(result["space_reclaimed_bytes"],0)
            manifest=load_quarantine_manifest(result["manifest_path"])
            self.assertEqual(manifest["moved"][0]["status"],"QUARANTINED")
            restored=restore_quarantined_files(result["moved"],confirm=CONFIRM_TOKEN)
            self.assertEqual(len(restored["restored"]),1)
            self.assertEqual(f.read_bytes(),b"cache-payload")

    def test_plan_drift_refused(self):
        with tempfile.TemporaryDirectory() as t:
            _,f,_,plan=self.fixture(Path(t))
            f.write_bytes(b"changed")
            result=execute_quarantine_plan(plan,confirm=CONFIRM_TOKEN)
            self.assertEqual(result["status"],"COMPLETED_WITH_ERRORS")
            self.assertTrue(f.exists())
            self.assertEqual(len(result["failed"]),1)

    def test_restore_never_overwrites_new_file(self):
        with tempfile.TemporaryDirectory() as t:
            _,f,_,plan=self.fixture(Path(t))
            result=execute_quarantine_plan(plan,confirm=CONFIRM_TOKEN)
            f.write_bytes(b"new data")
            restore=restore_quarantined_files(result["moved"],confirm=CONFIRM_TOKEN)
            self.assertEqual(len(restore["failed"]),1)
            self.assertEqual(f.read_bytes(),b"new data")

    def test_rejects_hardlinks(self):
        with tempfile.TemporaryDirectory() as t:
            base=Path(t); src=base/"Temp"; src.mkdir()
            f=src/"one.tmp"; f.write_bytes(b"same")
            link=src/"two.tmp"
            try:
                link.hardlink_to(f)
            except OSError:
                self.skipTest("hard links unavailable")
            plan=build_quarantine_plan(
                [{"path":str(f),"rule_id":"TEMP-USER-001"}],[str(src)],str(base/"Q")
            )
            self.assertEqual(len(plan["items"]),0)
            self.assertIn("硬链接",plan["rejected"][0]["reason"])

if __name__=="__main__": unittest.main()
