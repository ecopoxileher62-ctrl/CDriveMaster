import unittest
from cdrivemaster.analysis.system_governance import build_system_governance_advice

class SystemGovernanceAdviceTests(unittest.TestCase):
    def test_only_hibernation_is_counted_as_a_possible_upper_bound(self):
        report={
          "hiberfil":{"status":"FOUND","size_bytes":2*1024**3},
          "pagefile":{"status":"SUCCEEDED","total_allocated_mb":8192,"entries":[{"name":"C:\\pagefile.sys"}]},
          "shadow_storage":{"entries":[{"parsed":True,"used_bytes":1024,"maximum_bytes":4096}]},
          "restore_points":{"status":"SUCCEEDED","entries":[{"SequenceNumber":1}]},
          "winre":{"health":"HEALTHY","recovery_partition_count":1},
        }
        result=build_system_governance_advice(report)
        self.assertEqual(result["candidate_upper_bound_bytes"],2*1024**3)
        self.assertEqual(result["guaranteed_reclaimable_bytes"],0)
        by_id={x["id"]:x for x in result["items"]}
        self.assertEqual(by_id["pagefile"]["space_estimate_bytes"],0)
        self.assertEqual(by_id["vss"]["space_estimate_bytes"],0)
        self.assertEqual(by_id["winre"]["space_estimate_bytes"],0)
        self.assertFalse(any(x["automatically_executable"] for x in result["items"]))
    def test_missing_hibernation_does_not_invent_savings(self):
        result=build_system_governance_advice({"hiberfil":{"status":"NOT_FOUND"}})
        self.assertEqual(result["candidate_upper_bound_bytes"],0)
    def test_unknown_vss_data_is_not_treated_as_zero_or_reclaimable(self):
        result=build_system_governance_advice({"shadow_storage":{"parse_status":"UNPARSED"}})
        item=next(x for x in result["items"] if x["id"]=="vss")
        self.assertIsNone(item["space_estimate_bytes"])
        self.assertEqual(item["estimate_type"],"UNKNOWN")
    def test_winre_always_protected_even_when_disabled_or_unknown(self):
        for state in ("DISABLED","UNKNOWN","ATTENTION","HEALTHY"):
            result=build_system_governance_advice({"winre":{"health":state}})
            item=next(x for x in result["items"] if x["id"]=="winre")
            self.assertEqual(item["space_estimate_bytes"],0)
            self.assertFalse(item["automatically_executable"])
    def test_empty_report_is_safe(self):
        result=build_system_governance_advice({})
        self.assertEqual(result["guaranteed_reclaimable_bytes"],0)
        self.assertEqual(result["automatically_executable_count"],0)
if __name__=="__main__": unittest.main()
