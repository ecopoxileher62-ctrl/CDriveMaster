import unittest

from cdrivemaster.recovery_center import build_recovery_assessment


class RecoveryAssessmentTests(unittest.TestCase):
    def record(self, **overrides):
        record = {
            "record_id": "test-001",
            "operation": "PAGEFILE_MIGRATION",
            "phase": "AWAITING_REBOOT",
            "status": "CONFIGURED_REBOOT_REQUIRED",
            "before": {"prechange_snapshot_path": "C:/Users/Test/snapshot.json"},
            "after": {"exit_code": 0},
            "details": {},
            "_integrity": {"status": "INTEGRITY_OK", "verified": True},
        }
        record.update(overrides)
        return record

    def test_pagefile_waits_for_reboot_verification(self):
        result = build_recovery_assessment(self.record())
        self.assertEqual(result["level"], "VERIFY_AFTER_REBOOT")
        self.assertFalse(result["automatic_rollback"])
        self.assertTrue(any("崩溃转储" in step for step in result["steps"]))

    def test_timeout_never_recommends_blind_retry(self):
        result = build_recovery_assessment(self.record(status="TIMEOUT", phase="INTERRUPTED"))
        self.assertEqual(result["level"], "REVIEW_REQUIRED")
        self.assertTrue(any("不要立即重复执行" in step for step in result["steps"]))

    def test_corrupt_integrity_blocks_recovery_from_record(self):
        result = build_recovery_assessment(self.record(
            status="FAILED",
            _integrity={"status": "INTEGRITY_MISMATCH", "verified": False},
        ))
        self.assertEqual(result["level"], "BLOCKED")
        self.assertTrue(any("暂停依赖" in step for step in result["steps"]))

    def test_restore_point_is_independently_verified(self):
        result = build_recovery_assessment(self.record(
            operation="CREATE_SYSTEM_RESTORE_POINT",
            status="UNVERIFIED",
            phase="NEEDS_REVIEW",
        ))
        self.assertEqual(result["level"], "VERIFY_MANUALLY")
        self.assertTrue(any("还原点不是个人文件备份" in step for step in result["steps"]))

    def test_success_does_not_trigger_unnecessary_rollback(self):
        result = build_recovery_assessment(self.record(
            status="SUCCEEDED", phase="COMPLETED",
            operation="HIBERNATION_TOGGLE",
        ))
        self.assertEqual(result["level"], "NO_ROLLBACK_INDICATED")
        self.assertFalse(result["automatic_rollback"])

    def test_unknown_operation_stays_conservative_and_read_only(self):
        result = build_recovery_assessment(self.record(
            operation="UNKNOWN_OPERATION", status="MYSTERY", phase="MYSTERY",
        ))
        self.assertEqual(result["level"], "MANUAL_ASSESSMENT")
        self.assertTrue(result["read_only"])
        self.assertFalse(result["automatic_rollback"])


if __name__ == "__main__":
    unittest.main()
