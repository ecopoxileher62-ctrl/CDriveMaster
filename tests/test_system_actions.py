import os
import unittest
from unittest.mock import Mock, patch
from cdrivemaster.analysis.system_actions import (
    CONFIRM_TOKEN, build_component_cleanup_plan, execute_component_cleanup
)

class ComponentCleanupTests(unittest.TestCase):
    def test_plan_is_read_only_and_does_not_promise_savings(self):
        plan = build_component_cleanup_plan("/tmp")
        self.assertFalse(plan["execution_enabled"])
        self.assertIsNone(plan["estimated_reclaim_bytes"])
        self.assertFalse(plan["reset_base"])
        self.assertFalse(plan["reversible"])

    def test_requires_exact_confirmation(self):
        plan = build_component_cleanup_plan("/tmp")
        with self.assertRaises(PermissionError):
            execute_component_cleanup(plan, confirmation="yes")

    @patch("cdrivemaster.analysis.system_actions.os.name", "posix")
    def test_non_windows_blocked(self):
        plan = build_component_cleanup_plan("/tmp")
        with self.assertRaises(OSError):
            execute_component_cleanup(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: True)

    @patch("cdrivemaster.analysis.system_actions.os.name", "nt")
    def test_admin_required(self):
        plan = build_component_cleanup_plan("/tmp")
        with self.assertRaises(PermissionError):
            execute_component_cleanup(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: False)

    @patch("cdrivemaster.analysis.system_actions.os.name", "nt")
    def test_fixed_command_no_resetbase_and_no_shell(self):
        plan = build_component_cleanup_plan("/tmp")
        fake = Mock(return_value=Mock(returncode=0, stdout="ok", stderr=""))
        result = execute_component_cleanup(
            plan, confirmation=CONFIRM_TOKEN, runner=fake, admin_check=lambda: True
        )
        self.assertEqual(result["status"], "SUCCEEDED")
        args, kwargs = fake.call_args
        self.assertIn("/StartComponentCleanup", args[0])
        self.assertNotIn("/ResetBase", args[0])
        self.assertFalse(kwargs["shell"])

if __name__ == "__main__":
    unittest.main()
