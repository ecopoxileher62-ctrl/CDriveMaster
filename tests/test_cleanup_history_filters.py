import unittest
from cdrivemaster.analysis.cleanup_history import filter_history_events


class CleanupHistoryFilterTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"recorded_at":"2026-12-28T10:00:00Z","action":"Chrome Cache",
             "status":"SUCCEEDED","successful":True,"measured_delta_bytes":1024,
             "source":"C:/Chrome"},
            {"recorded_at":"2026-12-27T10:00:00Z","action":"Edge Cache",
             "status":"FAILED","successful":False,"measured_delta_bytes":None,
             "source":"C:/Edge","error":"locked"},
            {"recorded_at":"2026-12-26T10:00:00Z","action":"DISM",
             "status":"SUCCEEDED","successful":True,"measured_delta_bytes":None},
        ]

    def test_filters_by_status_and_search(self):
        result=filter_history_events(self.rows,status="失败",query="locked")
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["action"],"Edge Cache")

    def test_filters_date_range_inclusive(self):
        result=filter_history_events(self.rows,date_from="2026-12-27",date_to="2026-12-28")
        self.assertEqual(len(result),2)

    def test_unmeasured_filter(self):
        result=filter_history_events(self.rows,status="未测量")
        self.assertEqual(len(result),2)

    def test_invalid_date_format_rejected(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            filter_history_events(self.rows, date_from="2026/12/27")

    def test_reversed_date_range_rejected(self):
        with self.assertRaises(ValueError):
            filter_history_events(self.rows,date_from="2026-12-29",date_to="2026-12-28")


if __name__=="__main__":
    unittest.main()
