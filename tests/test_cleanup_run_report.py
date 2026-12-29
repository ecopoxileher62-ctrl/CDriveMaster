import tempfile
import unittest
from pathlib import Path

from cdrivemaster.analysis.cleanup_run_report import build_cleanup_run_report
from cdrivemaster.analysis.space_ledger import list_space_events


class CleanupRunReportTests(unittest.TestCase):
    def test_measured_delta_is_recorded_and_logical_bytes_remain_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            report = build_cleanup_run_report({
                "schema": "test.cleanup.v1",
                "status": "SUCCEEDED",
                "path": "C:/Temp",
                "removed_file_count": 2,
                "removed_logical_bytes": 900,
                "space_measurement": {
                    "status": "MEASURED",
                    "verified_free_space_delta_bytes": 700,
                    "notice": "同一卷前后净变化",
                },
            }, action="临时文件清理", ledger_path=ledger)
            self.assertEqual(report["logical_deleted_bytes"], 900)
            self.assertEqual(report["measured_net_free_delta_bytes"], 700)
            self.assertTrue(report["ledger_recorded"])
            events = list_space_events(ledger)["events"]
            self.assertEqual(events[0]["measured_net_free_delta_bytes"], 700)
            self.assertEqual(events[0]["logical_bytes_evacuated"], 900)

    def test_unknown_measurement_is_not_replaced_by_logical_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            report = build_cleanup_run_report({
                "status": "PARTIAL",
                "removed_logical_bytes": 1234,
                "space_measurement": {
                    "status": "UNVERIFIED",
                    "verified_free_space_delta_bytes": None,
                },
            }, action="test", ledger_path=ledger)
            self.assertEqual(report["logical_deleted_bytes"], 1234)
            self.assertIsNone(report["measured_net_free_delta_bytes"])
            self.assertEqual(list_space_events(ledger)["events"][0]["measured_net_free_delta_bytes"], None)

    def test_cache_legacy_measurement_field_is_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = build_cleanup_run_report({
                "status": "SUCCEEDED",
                "actual_free_space_delta_bytes": 512,
                "removed_file_count": 1,
                "removed_bytes": 600,
            }, action="应用缓存清理", ledger_path=Path(tmp) / "ledger.json")
            self.assertEqual(report["measured_net_free_delta_bytes"], 512)
            self.assertEqual(report["logical_deleted_bytes"], 600)

    def test_replayed_result_is_deduplicated_in_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.json"
            payload = {
                "schema": "test.cleanup.v1",
                "status": "SUCCEEDED",
                "path": "C:/Temp",
                "completed_at": "2026-12-29T00:00:00+00:00",
                "space_measurement": {
                    "status": "MEASURED",
                    "verified_free_space_delta_bytes": 2048,
                },
            }
            first = build_cleanup_run_report(payload, action="temp", ledger_path=ledger)
            second = build_cleanup_run_report(payload, action="temp", ledger_path=ledger)
            self.assertTrue(first["ledger_recorded"])
            self.assertTrue(second["ledger_duplicate"])
            self.assertEqual(list_space_events(ledger)["total_count"], 1)

    def test_ledger_write_failure_is_reported_without_losing_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_parent = Path(tmp) / "not-a-directory"
            bad_parent.write_text("x", encoding="utf-8")
            report = build_cleanup_run_report(
                {"status": "SUCCEEDED", "removed_logical_bytes": 100},
                action="test", ledger_path=bad_parent / "ledger.json"
            )
            self.assertEqual(report["status"], "SUCCEEDED")
            self.assertFalse(report["ledger_recorded"])
            self.assertTrue(report["ledger_error"])


if __name__ == "__main__":
    unittest.main()
