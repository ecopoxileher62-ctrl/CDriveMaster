import unittest
from cdrivemaster.analysis.cache_opportunities import build_cache_opportunity_report


class CacheOpportunityTests(unittest.TestCase):
    def test_browser_cache_readiness_respects_process_state(self):
        app = {"applications": [
            {"application":"Chrome","candidate_files":10,"candidate_logical_bytes":5000,"process_state":"NOT_DETECTED"},
            {"application":"Edge","candidate_files":5,"candidate_logical_bytes":9000,"process_state":"RUNNING"},
            {"application":"Firefox","candidate_files":2,"candidate_logical_bytes":1000,"process_state":"UNKNOWN"},
        ]}
        report = build_cache_opportunity_report(app, {})
        by_name = {x["application"]:x for x in report["items"]}
        self.assertEqual(by_name["Chrome"]["priority"],"较高")
        self.assertEqual(by_name["Edge"]["priority"],"暂缓")
        self.assertEqual(by_name["Firefox"]["priority"],"暂缓")

    def test_developer_cache_requires_accessible_path(self):
        dev = {"package_managers":[
            {"tool":"pip","application":"pip cache","path":"C:/cache","path_state":"可访问",
             "measurement":{"files":4,"logical_bytes":400,"error_count":0}},
            {"tool":"npm","application":"npm cache","path":"C:/bad","path_state":"部分不可读",
             "measurement":{"files":8,"logical_bytes":800,"error_count":2}},
        ]}
        report = build_cache_opportunity_report({},dev)
        by_name={x["application"]:x for x in report["items"]}
        self.assertEqual(by_name["pip cache"]["priority"],"中")
        self.assertEqual(by_name["npm cache"]["priority"],"暂缓")

    def test_does_not_claim_combined_total_or_verified_reclaim(self):
        app={"applications":[{"application":"Chrome","candidate_files":1,
            "candidate_logical_bytes":100,"process_state":"NOT_DETECTED"}]}
        dev={"package_managers":[{"tool":"pip","path_state":"可访问",
            "measurement":{"files":1,"logical_bytes":200,"error_count":0}}]}
        report=build_cache_opportunity_report(app,dev)
        self.assertIsNone(report["combined_candidate_bytes"])
        self.assertIsNone(report["verified_reclaim_bytes"])
        self.assertFalse(report["execution_authorized"])
        self.assertTrue(all(not x["execution_authorized"] for x in report["items"]))

    def test_empty_reports_are_valid(self):
        report=build_cache_opportunity_report(None,None)
        self.assertEqual(report["item_count"],0)
        self.assertEqual(report["browser_media_candidate_bytes"],0)
        self.assertEqual(report["developer_cache_candidate_bytes"],0)

    def test_limit_is_applied(self):
        app={"applications":[
            {"application":f"Browser{i}","candidate_files":1,"candidate_logical_bytes":i,
             "process_state":"NOT_DETECTED"} for i in range(10)
        ]}
        report=build_cache_opportunity_report(app,{},limit=3)
        self.assertEqual(report["item_count"],3)

if __name__=="__main__":unittest.main()
