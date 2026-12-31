import unittest
from cdrivemaster.gui import build_cleanup_history_dashboard, read_cleanup_history_dashboard


class CleanupHistoryDashboardTests(unittest.TestCase):
    def test_uses_only_successful_measured_net_delta(self):
        result=build_cleanup_history_dashboard({
            "event_count":5,
            "successful_measured_event_count":2,
            "successful_net_free_delta_bytes":9999,
            "successful_net_free_delta_by_volume":{"C:":4096,"D:":5903},
            "failed_event_count":1,
            "unmeasured_event_count":2,
            "notice":"ledger notice",
        })
        self.assertTrue(result["available"])
        self.assertEqual(result["verified_net_free_delta_bytes"],4096)
        self.assertEqual(result["event_count"],5)
        self.assertEqual(result["failed_event_count"],1)

    def test_missing_ledger_data_is_not_fabricated_as_zero(self):
        result=build_cleanup_history_dashboard(error="ledger corrupt")
        self.assertFalse(result["available"])
        self.assertIsNone(result["verified_net_free_delta_bytes"])
        self.assertIn("ledger corrupt",result["notice"])

    def test_empty_valid_ledger_has_zero_history(self):
        result=build_cleanup_history_dashboard({})
        self.assertTrue(result["available"])
        self.assertEqual(result["event_count"],0)
        self.assertEqual(result["verified_net_free_delta_bytes"],0)

    def test_reader_failure_does_not_break_dashboard(self):
        def broken_reader():
            raise OSError("access denied")
        result=read_cleanup_history_dashboard(broken_reader)
        self.assertFalse(result["available"])
        self.assertIsNone(result["verified_net_free_delta_bytes"])


if __name__=="__main__":
    unittest.main()
