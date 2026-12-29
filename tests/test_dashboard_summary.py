import unittest
from cdrivemaster.analysis.dashboard import build_dashboard_summary

class DashboardSummaryTests(unittest.TestCase):
    def test_empty_report_is_safe_and_zeroed(self):
        result = build_dashboard_summary({})
        self.assertEqual(result["cache_candidate_count"], 0)
        self.assertEqual(result["candidate_logical_bytes"], 0)
        self.assertEqual(result["verified_reclaim_bytes"], 0)
        self.assertFalse(result["execution_performed"])

    def test_candidate_bytes_are_not_promoted_to_verified_reclaim(self):
        report = {
            "cleanup_preview": {"candidate_count": 12, "candidate_bytes": 5 * 1024**3},
            "opportunities": {
                "opportunity_count": 3,
                "totals": {"candidate_logical_bytes": 5 * 1024**3, "unknown_savings_items": 1},
                "top_opportunities": [
                    {"title": "复核缓存文件：浏览器缓存", "risk": "低"},
                    {"title": "Windows 组件存储维护", "risk": "中"},
                    {"title": "大型文件人工审查", "risk": "高"},
                ],
            },
        }
        result = build_dashboard_summary(report)
        self.assertEqual(result["candidate_logical_bytes"], 5 * 1024**3)
        self.assertEqual(result["verified_reclaim_bytes"], 0)
        self.assertEqual(result["cache_candidate_count"], 12)
        self.assertEqual(result["visible_action_groups"]["缓存候选"], 1)
        self.assertEqual(result["visible_action_groups"]["系统维护"], 1)
        self.assertEqual(result["visible_action_groups"]["人工评估"], 1)

    def test_missing_risk_is_unknown(self):
        result = build_dashboard_summary({
            "opportunities": {"top_opportunities": [{"title": "unclassified"}]}
        })
        self.assertEqual(result["risk_counts_in_top_list"]["未知"], 1)

if __name__ == "__main__":
    unittest.main()
