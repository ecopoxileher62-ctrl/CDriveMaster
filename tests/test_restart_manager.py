import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.restart_manager import check_directory_with_restart_manager
class FakeRestartManager:
    def __init__(self, processes=None): self.processes=processes or []; self.seen=[]
    def query_resources(self, files): self.seen=list(files); return self.processes
class RestartManagerTests(unittest.TestCase):
    def test_no_matching_resources_is_safe(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/"x.dat").write_text("x"); api=FakeRestartManager()
            result=check_directory_with_restart_manager(t,api=api)
            self.assertEqual(result["status"],"NO_MATCHING_PROCESS"); self.assertTrue(result["safe_to_switch"])
            self.assertEqual(len(api.seen),1); self.assertFalse(result["shutdown_requested"])
    def test_in_use_resource_blocks_switch(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/"x.dat").write_text("x")
            result=check_directory_with_restart_manager(t,api=FakeRestartManager([{"pid":77}]))
            self.assertEqual(result["status"],"IN_USE"); self.assertFalse(result["safe_to_switch"])
    def test_file_limit_fails_closed(self):
        with tempfile.TemporaryDirectory() as t:
            for i in range(3): (Path(t)/f"{i}.dat").write_text("x")
            result=check_directory_with_restart_manager(t,max_files=2,api=FakeRestartManager())
            self.assertEqual(result["status"],"UNKNOWN"); self.assertFalse(result["safe_to_switch"]); self.assertTrue(result["truncated"])
    def test_non_windows_reports_unsupported(self):
        import cdrivemaster.migration.restart_manager as mod
        if mod.os.name=="nt": self.skipTest("Windows native platform")
        with tempfile.TemporaryDirectory() as t:
            result=check_directory_with_restart_manager(t)
            self.assertEqual(result["status"],"UNSUPPORTED_PLATFORM"); self.assertFalse(result["safe_to_switch"])
if __name__=="__main__": unittest.main()
