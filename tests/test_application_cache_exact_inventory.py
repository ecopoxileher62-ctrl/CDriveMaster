import unittest
from cdrivemaster.analysis.application_cache import build_application_cache_report

class ApplicationCacheExactInventoryTests(unittest.TestCase):
    def _probe(self):
        return lambda: {"supported": True, "running": [], "error": None}

    def test_exact_file_inventory_replaces_aggregates(self):
        report = {
            "categories": {"EdgeHTTP缓存": {"files": 99, "bytes": 99999}},
            "candidates": [
                {"path": r"C:\Users\A\AppData\Local\Microsoft\Edge\User Data\Default\Cache\a", "category": "EdgeHTTP缓存", "size_bytes": 100},
                {"path": r"C:\Users\A\AppData\Local\Microsoft\Edge\User Data\Default\Cache\b", "category": "EdgeHTTP缓存", "size_bytes": 200},
            ],
        }
        result = build_application_cache_report(report, process_probe=self._probe())
        edge = next(x for x in result["applications"] if x["application"] == "Edge")
        self.assertEqual(edge["candidate_files"], 2)
        self.assertEqual(edge["candidate_logical_bytes"], 300)
        self.assertEqual(edge["inventory_precision"], "EXACT_FILE_PATHS")
        self.assertEqual(len(edge["categories"][0]["candidate_paths"]), 2)

    def test_duplicate_windows_path_is_counted_once_case_insensitive(self):
        report = {"candidates": [
            {"path": r"C:\Cache\entry.bin", "category": "EdgeHTTP缓存", "size_bytes": 500},
            {"path": r"c:\cache\ENTRY.bin", "category": "EdgeHTTP缓存", "size_bytes": 500},
        ]}
        result = build_application_cache_report(report, process_probe=self._probe())
        edge = next(x for x in result["applications"] if x["application"] == "Edge")
        self.assertEqual(edge["candidate_files"], 1)
        self.assertEqual(edge["candidate_logical_bytes"], 500)
        self.assertEqual(result["duplicate_path_entries_skipped"], 1)

    def test_unrelated_categories_are_not_attributed_to_an_app(self):
        report = {"candidates": [
            {"path": r"C:\Cache\foo", "category": "Unknown", "size_bytes": 1000},
        ]}
        result = build_application_cache_report(report, process_probe=self._probe())
        self.assertTrue(all(x["candidate_files"] == 0 for x in result["applications"]))

    def test_old_schema_uses_explicit_aggregate_fallback(self):
        report = {"categories": {"Firefox缓存": {"files": 3, "bytes": 700}}}
        result = build_application_cache_report(report, process_probe=self._probe())
        firefox = next(x for x in result["applications"] if x["application"] == "Firefox")
        self.assertEqual(firefox["candidate_files"], 3)
        self.assertEqual(firefox["candidate_logical_bytes"], 700)
        self.assertEqual(firefox["inventory_precision"], "CATEGORY_AGGREGATE_FALLBACK")

    def test_running_app_still_blocks_quarantine_consideration(self):
        report = {"candidates": [
            {"path": r"C:\Cache\entry", "category": "Chrome代码缓存", "size_bytes": 200}
        ]}
        result = build_application_cache_report(
            report, process_probe=lambda: {"supported": True, "running": ["chrome.exe"], "error": None}
        )
        chrome = next(x for x in result["applications"] if x["application"] == "Chrome")
        self.assertEqual(chrome["process_state"], "RUNNING")
        self.assertFalse(chrome["can_consider_quarantine"])

if __name__ == "__main__":
    unittest.main()
