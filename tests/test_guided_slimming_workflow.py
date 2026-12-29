import unittest
from cdrivemaster.gui import build_guided_slimming_workflow


class GuidedSlimmingWorkflowTests(unittest.TestCase):
    def test_no_plan_requires_scan(self):
        result=build_guided_slimming_workflow(None)
        self.assertEqual(result["status"],"NEEDS_SCAN")
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["automatic_deletion_count"],0)

    def test_low_risk_cache_is_next_step_but_not_auto_executed(self):
        result=build_guided_slimming_workflow({
            "items":[
                {"title":"Browser cache","risk":"低","requires_user_review":True},
                {"title":"Unknown","risk":"未知","requires_user_review":True},
            ],
            "system_governance":{"items":[{"id":"pagefile"}]},
        })
        self.assertEqual(result["status"],"REVIEW_CACHE_FIRST")
        self.assertIn("Browser cache",result["next_step"])
        self.assertEqual(result["low_or_medium_risk_count"],1)
        self.assertEqual(result["higher_or_unknown_risk_count"],1)
        self.assertEqual(result["system_governance_count"],1)
        self.assertFalse(result["execution_performed"])
        self.assertTrue(all(not step["destructive"] or step["state"]=="尚未授权"
                            for step in result["steps"]))

    def test_system_only_plan_is_not_misrepresented_as_cache_cleanup(self):
        result=build_guided_slimming_workflow({
            "items":[],
            "system_governance":{"items":[{"id":"winre"}]},
        })
        self.assertEqual(result["status"],"SYSTEM_REVIEW_ONLY")
        self.assertIn("单独评估",result["next_step"])

    def test_no_actions_state(self):
        result=build_guided_slimming_workflow({"items":[],"system_governance":{"items":[]}})
        self.assertEqual(result["status"],"NO_ACTIONS")


if __name__=="__main__":
    unittest.main()
