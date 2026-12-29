import unittest
from cdrivemaster.analysis.execution_center import build_execution_center_overview


class UnifiedExecutionCenterTests(unittest.TestCase):
    def test_ranks_known_low_risk_cache_ahead_of_unknown_and_preserves_no_authority(self):
        result = build_execution_center_overview({
            "candidates": [
                {"application": "Unknown folder", "category": "unknown", "path": "C:/x",
                 "risk": "HIGH"},
                {"application": "Browser cache", "category": "browser_rebuildable_cache",
                 "path": "C:/browser", "risk": "MEDIUM",
                 "discovery_path_reparse_checked": True, "migration_candidate": True},
            ],
            "protected_categories": ["credentials"],
        })
        self.assertEqual(result["items"][0]["title"], "Browser cache")
        self.assertEqual(result["items"][0]["priority_tier"], "优先预检")
        self.assertEqual(result["items"][0]["status"], "待文件级预检")
        self.assertIsNone(result["items"][0]["candidate_size_bytes"])
        self.assertEqual(result["items"][0]["verified_reclaim_bytes"], 0)
        self.assertFalse(result["items"][0]["execution_authorized"])
        self.assertEqual(result["automatic_deletion_count"], 0)

    def test_priority_is_stable_for_same_evidence(self):
        candidates = [
            {"application": "Edge", "category": "browser_rebuildable_cache",
             "path": "C:/edge", "risk": "MEDIUM"},
            {"application": "Chrome", "category": "browser_rebuildable_cache",
             "path": "C:/chrome", "risk": "MEDIUM"},
        ]
        first = build_execution_center_overview({"candidates": candidates})
        second = build_execution_center_overview({"candidates": candidates})
        self.assertEqual(
            [x["title"] for x in first["items"]],
            [x["title"] for x in second["items"]],
        )

    def test_system_governance_never_mixes_into_cache_priority(self):
        result = build_execution_center_overview(
            {"candidates": [{"application": "Cache", "category": "browser_rebuildable_cache",
                             "path": "C:/cache", "risk": "MEDIUM"}]},
            {"items": [{"id": "pagefile", "title": "Virtual memory",
                        "estimate_type": "PROTECTED_NOT_RECLAIMABLE"}]},
        )
        self.assertEqual(result["items"][0]["category"], "browser_rebuildable_cache")
        self.assertEqual(result["items"][1]["category"], "系统治理")
        self.assertEqual(result["protected_system_count"], 1)
        self.assertEqual(result["items"][1]["priority_tier"], "单独评估")

    def test_empty_discovery_is_not_misreported_as_cleanup_opportunity(self):
        result = build_execution_center_overview({})
        self.assertEqual(result["cache_candidate_count"], 0)
        self.assertEqual(result["automatic_deletion_count"], 0)
        self.assertEqual(result["items"], [])

    def test_duplicate_category_is_grouped_without_losing_candidates(self):
        result = build_execution_center_overview({
            "candidates": [
                {"application": "Chrome Default", "category": "browser", "path": "C:/a"},
                {"application": "Edge Default", "category": "browser", "path": "C:/b"},
            ]
        })
        self.assertEqual(result["cache_candidate_count"], 2)
        self.assertEqual(result["categories"]["browser"]["count"], 2)
        self.assertEqual(len(result["categories"]["browser"]["applications"]), 2)


if __name__ == "__main__":
    unittest.main()
