import unittest
from cdrivemaster.analysis.opportunities import build_opportunity_report

class OpportunityTests(unittest.TestCase):
    def test_hibernation_uses_real_file_size(self):
        report=build_opportunity_report(hibernation_plan={
            "hiberfil_exists":True,"hiberfil_size_bytes":2*1024**3,"hiberfil":"C:/hiberfil.sys"
        })
        row=report["top_opportunities"][0]
        self.assertEqual(row["bytes_upper_bound"],2*1024**3)
        self.assertEqual(report["totals"]["guaranteed_reclaim_bytes"],0)

    def test_winsxs_savings_are_unknown(self):
        report=build_opportunity_report(winsxs_plan={"anything":True})
        row=report["top_opportunities"][0]
        self.assertIsNone(row["bytes_upper_bound"])
        self.assertEqual(row["score"],0)

    def test_does_not_sum_appdata_overlapping_directories(self):
        report=build_opportunity_report(appdata_report={"findings":[
            {"path":"C:/Users/A/AppData","category":"parent","bytes":1000},
            {"path":"C:/Users/A/AppData/Local","category":"child","bytes":800}
        ]})
        self.assertEqual(report["totals"]["guaranteed_reclaim_bytes"],0)
        self.assertEqual(report["totals"]["unknown_savings_items"],2)

    def test_limit_is_bounded_and_read_only(self):
        report=build_opportunity_report(cleanup_preview={"candidates":[
            {"path":f"C:/Temp/{i}","size_bytes":100,"category":"temp","risk":"低","rule_id":"T"}
            for i in range(30)
        ]},limit=10)
        self.assertEqual(len(report["top_opportunities"]),10)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["execution_performed"])

if __name__=="__main__": unittest.main()
