import unittest
from cdrivemaster.analysis.application_cache import build_application_cache_report

class ApplicationCacheTests(unittest.TestCase):
    def report(self):
        return {
            "categories": {
                "EdgeHTTP缓存": {"files": 10, "bytes": 1000},
                "Chrome代码缓存": {"files": 5, "bytes": 500},
                "Firefox缓存": {"files": 2, "bytes": 200},
                "Adobe媒体缓存": {"files": 8, "bytes": 800},
            }
        }

    def test_groups_cache_candidates_per_application(self):
        result = build_application_cache_report(
            self.report(),
            process_probe=lambda: {"supported": True, "running": [], "error": None}
        )
        rows = {x["application"]: x for x in result["applications"]}
        self.assertEqual(rows["Edge"]["candidate_logical_bytes"], 1000)
        self.assertEqual(rows["Chrome"]["candidate_files"], 5)
        self.assertEqual(result["total_candidate_logical_bytes"], 2500)
        self.assertTrue(result["read_only"])
        self.assertFalse(result["execution_performed"])

    def test_running_app_blocks_quarantine_recommendation(self):
        result = build_application_cache_report(
            self.report(),
            process_probe=lambda: {
                "supported": True, "running": ["chrome.exe"], "error": None
            }
        )
        chrome = next(x for x in result["applications"] if x["application"] == "Chrome")
        self.assertEqual(chrome["process_state"], "RUNNING")
        self.assertFalse(chrome["can_consider_quarantine"])

    def test_unknown_process_state_fails_closed(self):
        result = build_application_cache_report(
            self.report(),
            process_probe=lambda: {
                "supported": True, "running": [], "error": "access denied"
            }
        )
        for row in result["applications"]:
            self.assertEqual(row["process_state"], "UNKNOWN")
            self.assertFalse(row["can_consider_quarantine"])

    def test_unsupported_platform_fails_closed(self):
        result = build_application_cache_report(
            self.report(),
            process_probe=lambda: {"supported": False, "running": [], "error": "unsupported"}
        )
        self.assertTrue(all(not x["can_consider_quarantine"] for x in result["applications"]))

if __name__ == "__main__":
    unittest.main()
