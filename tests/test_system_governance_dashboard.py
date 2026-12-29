import unittest
from cdrivemaster.system_governance_dashboard import build_system_governance_dashboard


class SystemGovernanceDashboardTests(unittest.TestCase):
    def test_unavailable_diagnostics_raise_check_priority(self):
        result = build_system_governance_dashboard({
            "hiberfil": {"status": "UNSUPPORTED_PLATFORM"},
            "pagefile": {"status": "OK"},
            "shadow_storage": {"status": "OK"},
            "restore_points": {"status": "OK"},
            "shadow_copies": {"status": "OK"},
            "winre": {"health": "HEALTHY"},
        })
        self.assertEqual(result["priority"], "CHECK_DIAGNOSTICS")
        self.assertEqual(result["counts"]["needs_check"], 2)

    def test_protected_components_never_become_reclaimable_actions(self):
        result = build_system_governance_dashboard({
            "hiberfil": {"status": "OK"},
            "pagefile": {"status": "OK"},
            "shadow_storage": {"status": "OK"},
            "restore_points": {"status": "OK"},
            "shadow_copies": {"status": "OK"},
            "winre": {"health": "HEALTHY"},
        }, {"guaranteed_reclaimable_bytes": 1234, "candidate_upper_bound_bytes": 9999})
        protected = [x for x in result["components"] if x["protected"]]
        self.assertGreaterEqual(len(protected), 4)
        self.assertTrue(all("不得" in x["action"] or "不要" in x["action"] or "保留" in x["action"] or "迁移前" in x["action"] for x in protected))
        self.assertEqual(result["guaranteed_reclaimable_bytes"], 1234)

    def test_unknown_state_never_claims_success_or_release(self):
        result = build_system_governance_dashboard({})
        self.assertEqual(result["priority"], "CHECK_DIAGNOSTICS")
        self.assertEqual(result["guaranteed_reclaimable_bytes"], 0)
        self.assertFalse(result["execution_performed"])

    def test_read_only_contract_is_explicit(self):
        result = build_system_governance_dashboard({"hiberfil": {"status": "OK"}})
        self.assertTrue(result["read_only"])
        self.assertFalse(result["execution_performed"])
        self.assertEqual(result["schema"], "cdrivemaster.system-governance-dashboard.v1")


if __name__ == "__main__":
    unittest.main()
