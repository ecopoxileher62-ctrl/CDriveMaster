import unittest

from cdrivemaster.analysis.cleanup_task_center import build_cleanup_task_center


class CleanupTaskCenterTests(unittest.TestCase):
    def test_same_and_nested_scopes_are_blocked(self):
        plan = {"items": [
            {"title": "浏览器缓存", "source": r"C:\Users\A\AppData\Cache",
             "risk": "低", "requires_user_review": True, "execution_authorized": False},
            {"title": "缓存子目录", "source": r"C:\Users\A\AppData\Cache\Code",
             "risk": "低", "requires_user_review": True, "execution_authorized": False},
            {"title": "临时目录", "source": r"C:\Users\A\Temp",
             "risk": "低", "requires_user_review": True, "execution_authorized": False},
        ]}
        result = build_cleanup_task_center(plan)
        self.assertEqual(result["overlapping_scope_task_count"], 2)
        self.assertEqual(result["tasks"][0]["task_status"], "BLOCKED_OVERLAPPING_SCOPE")
        self.assertEqual(result["tasks"][1]["task_status"], "BLOCKED_OVERLAPPING_SCOPE")
        self.assertEqual(result["tasks"][2]["task_status"], "WAITING_REVIEW")

    def test_candidate_sizes_are_never_summed(self):
        result = build_cleanup_task_center({"items": [
            {"title": "A", "source": "C:/A", "candidate_upper_bound_bytes": 100},
            {"title": "B", "source": "D:/B", "candidate_upper_bound_bytes": 200},
        ]})
        self.assertIsNone(result["candidate_upper_bound_sum_bytes"])
        self.assertFalse(result["candidate_sizes_additive"])

    def test_history_match_does_not_mark_task_complete(self):
        plan = {"items": [
            {"title": "Browser cache", "source": r"C:\Cache",
             "risk": "低", "requires_user_review": True, "execution_authorized": False}
        ]}
        events = [{"event_id": "evt-1", "action": "Browser cache", "source": r"C:\Cache",
                   "successful": True}]
        result = build_cleanup_task_center(plan, events)
        task = result["tasks"][0]
        self.assertEqual(task["matched_history_event_ids"], ["evt-1"])
        self.assertEqual(task["task_status"], "WAITING_REVIEW")
        self.assertEqual(result["completed_count"], 0)

    def test_unknown_risk_is_not_batch_executable(self):
        result = build_cleanup_task_center({"items": [
            {"title": "Unknown item", "source": "", "risk": "未知"}
        ]})
        task = result["tasks"][0]
        self.assertTrue(any("风险较高或未知" in x for x in task["blockers"]))
        self.assertFalse(task["execution_authorized"])
        self.assertFalse(result["execution_performed"])

    def test_empty_plan_has_complete_progress(self):
        result = build_cleanup_task_center({"items": []})
        self.assertEqual(result["progress_percent"], 100)
        self.assertEqual(result["task_count"], 0)


if __name__ == "__main__":
    unittest.main()
