import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.update_cache import build_update_cache_report


def stopped(name):
    return {"name":name,"status":"QUERY_OK","state":"STOPPED","read_only":True}

def no_reboot():
    return {"status":"CHECKED","pending":False,"indicators":[]}


class UpdateCacheAssessmentTests(unittest.TestCase):
    def test_quiescent_candidate_requires_fresh_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"SoftwareDistribution"/"Download"
            target.mkdir(parents=True)
            (target/"a.bin").write_bytes(b"x"*100)
            report=build_update_cache_report(tmp,service_query=stopped,pending_reboot_query=no_reboot)
        self.assertEqual(report["assessment"],"QUIESCENT_CANDIDATE_REQUIRES_FRESH_CONFIRMATION")
        self.assertFalse(report["cleanup_enabled"])
        self.assertEqual(report["measurement"]["bytes"],100)

    def test_running_service_blocks_candidate(self):
        def running(name):
            return {"name":name,"status":"QUERY_OK","state":"RUNNING"}
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"SoftwareDistribution"/"Download";target.mkdir(parents=True)
            report=build_update_cache_report(tmp,service_query=running,pending_reboot_query=no_reboot)
        self.assertEqual(report["assessment"],"UPDATE_SERVICES_ACTIVE_OR_UNKNOWN")
        self.assertEqual(len(report["service_blockers"]),2)

    def test_unknown_pending_reboot_blocks_candidate(self):
        unknown=lambda:{"status":"PARTIAL","pending":None,"indicators":[]}
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"SoftwareDistribution"/"Download";target.mkdir(parents=True)
            report=build_update_cache_report(tmp,service_query=stopped,pending_reboot_query=unknown)
        self.assertEqual(report["assessment"],"PENDING_REBOOT_OR_UNKNOWN")

    def test_pending_reboot_blocks_candidate(self):
        pending=lambda:{"status":"CHECKED","pending":True,"indicators":["RebootRequired"]}
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"SoftwareDistribution"/"Download";target.mkdir(parents=True)
            report=build_update_cache_report(tmp,service_query=stopped,pending_reboot_query=pending)
        self.assertEqual(report["assessment"],"PENDING_REBOOT_OR_UNKNOWN")

    def test_reparse_target_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); actual=root/"real"; actual.mkdir()
            link=root/"SoftwareDistribution"/"Download"
            link.parent.mkdir()
            try: link.symlink_to(actual,target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            report=build_update_cache_report(tmp,service_query=stopped,pending_reboot_query=no_reboot)
        self.assertEqual(report["target_state"],"REPARSE_POINT_BLOCKED")
        self.assertEqual(report["assessment"],"INCOMPLETE_OR_UNSAFE_SCAN")

if __name__=="__main__":unittest.main()
