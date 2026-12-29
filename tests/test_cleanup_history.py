import json
import tempfile
import unittest
from pathlib import Path

from cdrivemaster.analysis.space_ledger import record_space_event, list_space_events
from cdrivemaster.analysis.cleanup_history import build_history_view


class CleanupHistoryTests(unittest.TestCase):
    def test_returns_newest_first_and_keeps_failed_events_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            record_space_event({
                "schema":"test.v1","status":"SUCCEEDED","created_at":"2026-12-01T00:00:00Z",
                "measured_net_free_delta_bytes":100,"logical_bytes_evacuated":120,
            },action="Cache A",ledger_path=path)
            record_space_event({
                "schema":"test.v1","status":"FAILED","created_at":"2026-12-02T00:00:00Z",
                "error":"locked",
            },action="Cache B",ledger_path=path)
            result=build_history_view(path)
            self.assertEqual(result["total_count"],2)
            self.assertEqual(result["display_events"][0]["action"],"Cache B")
            self.assertFalse(result["display_events"][0]["successful"])
            self.assertEqual(result["display_events"][0]["error"],"locked")
            self.assertEqual(result["display_events"][1]["measured_delta_bytes"],100)

    def test_limit_is_bounded_and_reports_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"ledger.json"
            for i in range(3):
                record_space_event({
                    "schema":"test.v1","status":"SUCCEEDED",
                    "created_at":f"2026-12-0{i+1}T00:00:00Z",
                    "measured_net_free_delta_bytes":i,
                },action=f"Action {i}",ledger_path=path)
            result=list_space_events(path,limit=2)
            self.assertEqual(result["returned_count"],2)
            self.assertTrue(result["truncated"])
            self.assertEqual(result["total_count"],3)

    def test_rejects_unbounded_limit(self):
        with self.assertRaises(ValueError):
            list_space_events(limit=5001)

    def test_empty_ledger_is_a_valid_empty_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=build_history_view(Path(tmp)/"missing.json")
            self.assertEqual(result["display_events"],[])
            self.assertEqual(result["total_count"],0)


if __name__=="__main__":
    unittest.main()
