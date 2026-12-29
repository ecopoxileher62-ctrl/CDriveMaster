import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.staging import (
    build_migration_plan, execute_staging_copy, verify_staged_copy_for_release
)

def no_processes(_path):
    return {"status":"NO_MATCHING_PROCESS","safe_to_switch":True,"errors":[],"truncated":False,"processes":[]}

class MigrationReverificationTests(unittest.TestCase):
    def _stage(self, root):
        src=root/"source"; dst=root/"other-volume"
        src.mkdir(); dst.mkdir()
        (src/"nested").mkdir()
        (src/"nested"/"file.dat").write_bytes(b"payload"*1024)
        plan=build_migration_plan(str(src),str(dst),min_free_margin_bytes=0)
        result=execute_staging_copy(plan,confirm=True)
        return src,Path(result["staging_directory"]),result

    def test_reverification_passes_for_unchanged_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            report=verify_staged_copy_for_release(result,process_checker=no_processes,volume_checker=lambda _s,_t: True)
            self.assertTrue(report["ready_for_manual_release_review"])
            self.assertEqual(report["verified_file_count"],1)
            self.assertFalse(report["deletion_authorized"])
            self.assertTrue((src/"nested"/"file.dat").exists())

    def test_modified_target_blocks_release_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            (target/"nested"/"file.dat").write_bytes(b"tampered")
            report=verify_staged_copy_for_release(result,process_checker=no_processes,volume_checker=lambda _s,_t: True)
            self.assertFalse(report["ready_for_manual_release_review"])
            self.assertGreaterEqual(len(report["mismatches"]),1)
            self.assertTrue((src/"nested"/"file.dat").exists())

    def test_extra_source_file_blocks_release_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            (src/"extra.txt").write_text("new")
            report=verify_staged_copy_for_release(result,process_checker=no_processes,volume_checker=lambda _s,_t: True)
            self.assertEqual(report["status"],"BLOCKED_FILE_SET_MISMATCH")
            self.assertTrue((src/"extra.txt").exists())

    def test_process_in_use_blocks_release_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            checker=lambda _p: {"status":"IN_USE","safe_to_switch":False,"errors":[],"truncated":False,"processes":[{"pid":123}]}
            report=verify_staged_copy_for_release(result,process_checker=checker,volume_checker=lambda _s,_t: True)
            self.assertFalse(report["ready_for_manual_release_review"])
            self.assertEqual(report["process_check"]["status"],"IN_USE")

    def test_unknown_process_state_blocks_release_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            checker=lambda _p: {"status":"UNKNOWN","safe_to_switch":False,"errors":["scan incomplete"],"truncated":True}
            report=verify_staged_copy_for_release(result,process_checker=checker,volume_checker=lambda _s,_t: True)
            self.assertFalse(report["ready_for_manual_release_review"])

    def test_same_volume_is_rejected_without_test_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            src,target,result=self._stage(Path(tmp))
            with self.assertRaises(ValueError):
                verify_staged_copy_for_release(result,process_checker=no_processes)

    def test_partial_copy_cannot_be_reverified(self):
        with self.assertRaises(ValueError):
            verify_staged_copy_for_release({"status":"COPY_FAILED_PARTIAL_STAGING_RETAINED"},process_checker=no_processes,volume_checker=lambda _s,_t: True)

if __name__=="__main__":
    unittest.main()
