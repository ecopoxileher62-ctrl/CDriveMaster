import unittest
from cdrivemaster.analysis.cleanup_report import build_cleanup_transaction_report


class CleanupTransactionReportTests(unittest.TestCase):
    def test_success_report_keeps_candidate_logical_and_measured_values_separate(self):
        report = build_cleanup_transaction_report({
            "schema": "cache-result.v1",
            "status": "CACHE_EVACUATED_BACKUP_RETAINED",
            "application": "Chrome",
            "logical_bytes_evacuated": 9000,
            "measured_volume_free_delta": 7000,
            "candidate_reclaim_upper_bound_bytes": 12000,
            "backup_verified": True,
            "backup_retained": True,
            "source_files_deleted": True,
            "files_backed_up_and_deleted": 15,
        })
        self.assertTrue(report["successful"])
        self.assertEqual(report["planned_candidate_upper_bound_bytes"], 12000)
        self.assertEqual(report["logical_bytes_processed"], 9000)
        self.assertEqual(report["measured_net_free_delta_bytes"], 7000)
        self.assertEqual(report["measurement_status"], "NET_INCREASE_OBSERVED")
        self.assertTrue(report["backup_verified"])

    def test_failure_report_does_not_claim_success_or_measured_savings(self):
        report = build_cleanup_transaction_report({
            "status": "CLEANUP_FAILED_ROLLBACK_INCOMPLETE",
            "error": "restore failed",
            "logical_bytes_evacuated": 400,
        })
        self.assertFalse(report["successful"])
        self.assertIsNone(report["measured_net_free_delta_bytes"])
        self.assertEqual(report["measurement_status"], "UNMEASURED")
        self.assertEqual(report["rollback_status"], "INCOMPLETE")
        self.assertEqual(report["logical_bytes_processed"], 400)

    def test_negative_measurement_is_visible(self):
        report = build_cleanup_transaction_report({
            "status": "SUCCEEDED",
            "measured_net_free_delta_bytes": -1024,
        })
        self.assertEqual(report["measurement_status"], "NET_DECREASE_OBSERVED")
        self.assertEqual(report["measured_net_free_delta_bytes"], -1024)

    def test_boolean_is_not_accepted_as_numeric_measurement(self):
        report = build_cleanup_transaction_report({
            "status": "SUCCEEDED",
            "measured_net_free_delta_bytes": True,
        })
        self.assertIsNone(report["measured_net_free_delta_bytes"])


if __name__ == "__main__":
    unittest.main()
