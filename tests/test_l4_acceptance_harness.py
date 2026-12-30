import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class L4AcceptanceHarnessTests(unittest.TestCase):
    def test_harness_exists_with_expected_cases(self):
        script = (ROOT / "tools/acceptance/l4_live_acceptance.py").read_text(encoding="utf-8")
        for case in (
            "live_readonly_diagnostics",
            "live_cross_volume_cleanup",
            "live_long_path",
            "live_gui_window",
            "live_dpi_geometry",
            "live_high_impact_readiness",
        ):
            self.assertIn(case, script)

    def test_harness_never_executes_high_impact_changes(self):
        script = (ROOT / "tools/acceptance/l4_live_acceptance.py").read_text(encoding="utf-8")
        # The risky commands may only appear as recorded, reversible plans.
        self.assertIn("powercfg /hibernate off", script)
        self.assertIn("vssadmin resize shadowstorage", script)
        self.assertIn('"executed": False', script)
        self.assertIn("executed_changes", script)
        # No live high-impact invocation is allowed anywhere in the harness.
        self.assertNotIn("Checkpoint-Computer", script)
        self.assertNotIn('"powercfg", "/hibernate"', script)
        self.assertNotIn('"vssadmin", "resize"', script)
        self.assertNotIn("Set-CimInstance -", script)

    def test_harness_uses_real_engine_and_measurement(self):
        script = (ROOT / "tools/acceptance/l4_live_acceptance.py").read_text(encoding="utf-8")
        self.assertIn("build_cache_cleanup_plan", script)
        self.assertIn("execute_cache_cleanup", script)
        self.assertIn("restore_cache_cleanup_backup", script)
        self.assertIn("check_directory_with_restart_manager", script)
        self.assertIn("capture_free_space", script)

    def test_live_report_is_present_and_passing(self):
        report_path = ROOT / "docs/G8.4_L4_LIVE_ACCEPTANCE_REPORT.json"
        self.assertTrue(report_path.is_file())
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["evidence_level"], "L4 live Windows machine acceptance")
        summary = payload["summary"]
        self.assertEqual(summary["failed"], 0, summary)
        self.assertGreaterEqual(summary["passed"], 6)
        self.assertEqual(payload["cases"]["live_cross_volume_cleanup"]["status"], "PASS")
        self.assertEqual(payload["cases"]["live_long_path"]["status"], "PASS")
        self.assertEqual(payload["cases"]["live_dpi_geometry"]["status"], "PASS")
        self.assertEqual(payload["cases"]["live_high_impact_readiness"]["executed_changes"], [])


if __name__ == "__main__":
    unittest.main()
