import unittest
from unittest.mock import patch
from cdrivemaster.gui import build_readonly_analysis, format_bytes, summarize_scan

class FakeScanner:
    def __init__(self, root): self.root = root
    def scan(self):
        return {
            "volume": {"total_bytes": 1000, "free_bytes": 250},
            "totals": {"file_count": 10, "directory_count": 4, "error_count": 0},
            "categories": [],
            "largest_files": [],
            "scan_seconds": 0.01,
        }

class GuiIntegrationTests(unittest.TestCase):
    def test_format_bytes(self):
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(None), "未知")

    def test_summary(self):
        result = summarize_scan({
            "volume": {"total_bytes": 1000, "free_bytes": 250},
            "totals": {"file_count": 10, "directory_count": 4, "error_count": 2}
        })
        self.assertEqual(result["used"], "750 B")
        self.assertEqual(result["free"], "250 B")

    @patch("cdrivemaster.gui.analyze_component_store", return_value={
        "schema": "cdrivemaster.component-store-analysis.v1",
        "status": "SUCCEEDED", "read_only": True,
        "execution_performed": True, "cleanup_performed": False,
        "analysis": {}, "raw_output": "", "command": [],
    })
    @patch("cdrivemaster.gui.preview_cleanup_candidates", return_value={
        "candidate_count": 1, "candidate_bytes": 512, "candidates": [],
        "read_only": True
    })
    @patch("cdrivemaster.gui.build_hibernation_plan", return_value={
        "hiberfil_exists": True, "hiberfil_size_bytes": 1024
    })
    @patch("cdrivemaster.gui.build_component_cleanup_plan", return_value={
        "estimated_reclaim_bytes": None
    })
    def test_readonly_pipeline_integrates_sources(self, _winsxs, _hiber, _cleanup, _dism):
        report = build_readonly_analysis("C:/", scanner_factory=FakeScanner)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["execution_performed"])
        self.assertEqual(report["scan"]["totals"]["file_count"], 10)
        self.assertEqual(report["cleanup_preview"]["candidate_count"], 1)
        self.assertIn("opportunities", report)

if __name__ == "__main__":
    unittest.main()
