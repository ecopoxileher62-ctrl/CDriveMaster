import unittest
from cdrivemaster.analysis.cleanup_report import (
    build_cleanup_transaction_report,
    build_cleanup_impact_analysis,
)


class CleanupImpactAnalysisTests(unittest.TestCase):
    def test_retained_backup_on_same_volume_is_not_claimed_as_reclaim(self):
        report=build_cleanup_transaction_report({
            "status":"SUCCEEDED",
            "source":"C:\\Users\\A\\AppData\\Local\\Cache",
            "backup_directory":"C:\\CDriveMasterBackup\\batch-1",
            "backup_retained":True,
            "logical_bytes_evacuated":1024*1024,
            "measured_net_free_delta_bytes":-1024,
            "candidate_reclaim_upper_bound_bytes":2048*1024,
        })
        impact=report["impact_analysis"]
        self.assertTrue(impact["backup_same_volume_as_source"])
        self.assertEqual(impact["observed_result"],"卷可用空间净减少")
        self.assertIsNone(impact["verified_single_action_reclaim_bytes"])
        self.assertTrue(any("同一卷" in item for item in impact["cautions"]))

    def test_backup_on_other_volume_is_detected(self):
        report=build_cleanup_transaction_report({
            "status":"SUCCEEDED",
            "source":"C:\\Temp\\cache",
            "backup_directory":"D:\\Backups\\batch",
            "backup_retained":True,
            "measured_net_free_delta_bytes":4096,
        })
        self.assertFalse(report["impact_analysis"]["backup_same_volume_as_source"])

    def test_unknown_backup_volume_stays_unknown(self):
        impact=build_cleanup_impact_analysis({
            "source":"C:\\Temp",
            "backup_directory":"",
            "backup_retained":True,
            "measured_net_free_delta_bytes":None,
        })
        self.assertIsNone(impact["backup_same_volume_as_source"])
        self.assertEqual(impact["observed_result"],"未测量")
        self.assertIsNone(impact["verified_single_action_reclaim_bytes"])

    def test_no_measured_delta_never_claims_successful_reclaim(self):
        impact=build_cleanup_impact_analysis({
            "planned_candidate_upper_bound_bytes":5000,
            "logical_bytes_processed":3000,
            "measured_net_free_delta_bytes":None,
        })
        self.assertIn("不能报告实际释放收益",impact["conclusion"])
        self.assertIsNone(impact["verified_single_action_reclaim_bytes"])

    def test_negative_volume_delta_is_not_hidden(self):
        impact=build_cleanup_impact_analysis({
            "measured_net_free_delta_bytes":-500,
        })
        self.assertEqual(impact["observed_result"],"卷可用空间净减少")
        self.assertIn("净减少",impact["conclusion"])


if __name__=="__main__":
    unittest.main()
