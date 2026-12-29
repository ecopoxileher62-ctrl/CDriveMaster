import unittest
from cdrivemaster.analysis.one_click_plan import build_one_click_slimming_plan


class OneClickSlimmingPlanTests(unittest.TestCase):
    def test_plan_groups_actions_without_authorizing_execution(self):
        report={"action_queue":{"items":[
            {"title":"复核缓存文件：浏览器缓存","group":"缓存复核","risk":"低",
             "confidence":"高","bytes_upper_bound":1000,"source":"C:/cache",
             "evidence":"allow-listed cache","warning":"candidate only"},
            {"title":"休眠文件空间管理","group":"系统功能取舍","risk":"中",
             "confidence":"高","bytes_upper_bound":5000,"source":"hiberfil.sys"},
            {"title":"大型文件人工审查","group":"人工评估","risk":"高",
             "confidence":"低","bytes_upper_bound":9000,"source":"C:/data.bin"},
        ]}}
        plan=build_one_click_slimming_plan(report,generated_at="fixed")
        self.assertEqual(plan["plan_status"],"REVIEW_REQUIRED")
        self.assertEqual(plan["item_count"],3)
        self.assertEqual(plan["category_counts"]["CACHE_REVIEW"],1)
        self.assertEqual(plan["category_counts"]["SYSTEM_DECISION"],1)
        self.assertFalse(plan["execution_authorized"])
        self.assertFalse(plan["execution_performed"])
        self.assertEqual(plan["verified_reclaim_bytes"],0)
        self.assertTrue(all(x["requires_user_review"] for x in plan["items"]))

    def test_candidate_sizes_are_never_summed(self):
        report={"action_queue":{"items":[
            {"title":"A","source":"C:/parent","bytes_upper_bound":100},
            {"title":"B","source":"C:/parent/child","bytes_upper_bound":80},
        ]}}
        plan=build_one_click_slimming_plan(report)
        self.assertIsNone(plan["candidate_upper_bound_sum_bytes"])
        self.assertTrue(plan["candidate_upper_bounds_are_non_additive"])
        self.assertFalse(any(x["candidate_size_is_additive"] for x in plan["items"]))

    def test_empty_report_requests_scan(self):
        plan=build_one_click_slimming_plan({})
        self.assertEqual(plan["plan_status"],"NO_CANDIDATES")
        self.assertEqual(plan["item_count"],0)
        self.assertIn("全面扫描",plan["next_stage"])


    def test_system_governance_is_separate_and_protected(self):
        report = {
            "action_queue": {"items": []},
            "system_storage": {
                "hiberfil": {"status": "FOUND", "size_bytes": 3 * 1024**3},
                "pagefile": {"status": "SUCCEEDED", "total_allocated_mb": 8192,
                             "entries": [{"name": "C:\\\\pagefile.sys"}]},
                "shadow_storage": {"entries": [
                    {"parsed": True, "used_bytes": 1000, "maximum_bytes": 5000}
                ]},
                "restore_points": {"status": "SUCCEEDED", "entries": [{"SequenceNumber": 1}]},
                "winre": {"health": "HEALTHY", "recovery_partition_count": 1},
            },
        }
        plan = build_one_click_slimming_plan(report)
        lane = plan["system_governance"]
        self.assertEqual(lane["item_count"], 5)
        self.assertEqual(lane["protected_item_count"], 4)
        self.assertEqual(lane["guaranteed_reclaimable_bytes"], 0)
        self.assertEqual(lane["candidate_upper_bound_bytes"], 3 * 1024**3)
        self.assertEqual(plan["item_count"], 0)  # System tasks never masquerade as file-cleanup tasks.
        by_id = {x["id"]: x for x in lane["items"]}
        for protected in ("pagefile", "vss", "restore_points", "winre"):
            self.assertTrue(by_id[protected]["protected_from_one_click_cleanup"])
            self.assertFalse(by_id[protected]["execution_authorized"])
            self.assertFalse(by_id[protected]["automatically_executable"])

    def test_system_governance_empty_or_unknown_report_is_conservative(self):
        plan = build_one_click_slimming_plan({"system_storage": {}})
        lane = plan["system_governance"]
        self.assertEqual(lane["guaranteed_reclaimable_bytes"], 0)
        self.assertEqual(lane["automatically_executable_count"], 0)
        winre = next(x for x in lane["items"] if x["id"] == "winre")
        self.assertEqual(winre["estimate_type"], "PROTECTED_NOT_RECLAIMABLE")
        self.assertTrue(winre["protected_from_one_click_cleanup"])

    def test_unknown_recommendation_fails_to_manual_review(self):
        plan=build_one_click_slimming_plan({"action_queue":{"items":[
            {"title":"未知事项","risk":"未知","bytes_upper_bound":"bad"}
        ]}})
        item=plan["items"][0]
        self.assertEqual(item["category"],"MANUAL_REVIEW")
        self.assertIsNone(item["candidate_upper_bound_bytes"])
        self.assertFalse(item["execution_authorized"])

if __name__=="__main__": unittest.main()
