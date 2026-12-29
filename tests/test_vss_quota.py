import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.vss_quota import (
    CONFIRM_TOKEN, build_vss_quota_plan, execute_vss_quota_increase
)
from cdrivemaster.system_change_journal import read_system_change_record, verify_system_change_record

ENTRY={
 "for_volume":"\\\\?\\Volume{abc}\\ (C:)",
 "storage_volume":"\\\\?\\Volume{abc}\\ (C:)",
 "used_bytes":2*1024**3,
 "allocated_bytes":3*1024**3,
 "maximum_bytes":10*1024**3,
 "parsed":True,
}
class VssQuotaTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._journal_patch = patch(
            "cdrivemaster.system_change_journal._journal_directory",
            return_value=os.path.join(self._tmp.name, "journal"),
        )
        self._journal_patch.start()

    def tearDown(self):
        self._journal_patch.stop()
        self._tmp.cleanup()

    def plan(self,**kwargs):
        return build_vss_quota_plan(entry=ENTRY,desired_maximum_bytes=15*1024**3,
                                    is_windows=True,**kwargs)
    def test_increase_only_plan_is_read_only_and_never_deletes_snapshots(self):
        p=self.plan()
        self.assertTrue(p["read_only"])
        self.assertEqual(p["increase_bytes"],5*1024**3)
        self.assertFalse(p["may_delete_snapshots"])
    def test_rejects_quota_reduction_or_same_value(self):
        for value in (10*1024**3,8*1024**3):
            with self.assertRaises(ValueError):
                build_vss_quota_plan(entry=ENTRY,desired_maximum_bytes=value,is_windows=True)
    def test_rejects_incomplete_or_unparsed_entry(self):
        for entry in ({**ENTRY,"parsed":False},{k:v for k,v in ENTRY.items() if k!="used_bytes"}):
            with self.assertRaises(ValueError):
                build_vss_quota_plan(entry=entry,desired_maximum_bytes=15*1024**3,is_windows=True)
    def test_rejects_unrecognized_volume_identifier(self):
        with self.assertRaises(ValueError):
            build_vss_quota_plan(entry={**ENTRY,"for_volume":"unknown"},desired_maximum_bytes=15*1024**3,is_windows=True)
    @patch("cdrivemaster.analysis.vss_quota.os.name","nt")
    def test_confirmation_and_admin_required(self):
        p=self.plan()
        with self.assertRaises(PermissionError):
            execute_vss_quota_increase(p,confirmation="yes",admin_check=lambda:True)
        with self.assertRaises(PermissionError):
            execute_vss_quota_increase(p,confirmation=CONFIRM_TOKEN,admin_check=lambda:False)
    @patch("cdrivemaster.analysis.vss_quota.os.name","nt")
    def test_command_is_increase_only_and_no_shell(self):
        calls=[]
        def fake(argv,**kwargs):
            calls.append((argv,kwargs))
            return SimpleNamespace(returncode=0,stdout="success",stderr="")
        result=execute_vss_quota_increase(self.plan(),confirmation=CONFIRM_TOKEN,
                                          runner=fake,admin_check=lambda:True)
        self.assertEqual(result["status"],"SUCCEEDED_NEEDS_RESCAN")
        self.assertIn("resize",calls[0][0])
        self.assertIn("/maxsize=",calls[0][0][-1])
        self.assertFalse(calls[0][1]["shell"])
        self.assertEqual(result["snapshots_deleted_by_tool"],0)
    def test_plan_discloses_windows_snapshot_loss_risk(self):
        p = self.plan()
        self.assertTrue(p["windows_may_remove_shadow_copies"])
        self.assertFalse(p["reversible_by_tool"])
        self.assertIn("卷影副本消失", p["irreversible_warning"])
        self.assertTrue(any("卷影副本消失" in item for item in p["limitations"]))

    @patch("cdrivemaster.analysis.vss_quota.os.name","nt")
    def test_failure_is_not_reported_as_success(self):
        fake=lambda *a,**k:SimpleNamespace(returncode=5,stdout="",stderr="denied")
        result=execute_vss_quota_increase(self.plan(),confirmation=CONFIRM_TOKEN,
                                          runner=fake,admin_check=lambda:True)
        self.assertEqual(result["status"],"FAILED")

    @patch("cdrivemaster.analysis.vss_quota.os.name","nt")
    def test_execution_persists_verifiable_change_journal(self):
        fake=lambda *a,**k:SimpleNamespace(returncode=0,stdout="ok",stderr="")
        result=execute_vss_quota_increase(self.plan(),confirmation=CONFIRM_TOKEN,
                                          runner=fake,admin_check=lambda:True)
        self.assertTrue(result["journal_persisted"])
        record=read_system_change_record(result["journal_path"])
        self.assertEqual(record["operation"],"VSS_QUOTA_INCREASE")
        self.assertEqual(record["status"],"SUCCEEDED_NEEDS_RESCAN")
        self.assertTrue(record["details"]["windows_may_remove_shadow_copies"])
        self.assertTrue(verify_system_change_record(record)["verified"])

    @patch("cdrivemaster.analysis.vss_quota.os.name","nt")
    def test_timeout_persists_interrupted_journal(self):
        import subprocess
        def fake(*a,**k):
            raise subprocess.TimeoutExpired(cmd=a[0],timeout=1)
        result=execute_vss_quota_increase(self.plan(),confirmation=CONFIRM_TOKEN,
                                          runner=fake,admin_check=lambda:True)
        self.assertEqual(result["status"],"TIMEOUT")
        self.assertTrue(result["journal_persisted"])
        record=read_system_change_record(result["journal_path"])
        self.assertEqual(record["phase"],"INTERRUPTED")
        self.assertTrue(verify_system_change_record(record)["verified"])
if __name__=="__main__": unittest.main()
