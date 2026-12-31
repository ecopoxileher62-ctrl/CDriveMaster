import os
import tempfile
import unittest
from unittest.mock import Mock, patch
from cdrivemaster.analysis.system_actions import (
    CONFIRM_TOKEN, build_component_cleanup_plan, execute_component_cleanup
)
from cdrivemaster.system_change_journal import read_system_change_record, verify_system_change_record

class ComponentCleanupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._journal_patch = patch(
            "cdrivemaster.system_change_journal._journal_directory",
            return_value=os.path.join(self._tmp.name, "journal"),
        )
        self._journal_patch.start()

    def tearDown(self):
        self._journal_patch.stop()
        self._tmp.cleanup()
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

    @unittest.skipUnless(os.name == "nt", "Windows path semantics required")
    @patch("cdrivemaster.analysis.system_actions.os.name", "nt")
    def test_admin_required(self):
        plan = build_component_cleanup_plan("/tmp")
        with self.assertRaises(PermissionError):
            execute_component_cleanup(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: False)

    @unittest.skipUnless(os.name == "nt", "Windows path semantics required")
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
        self.assertTrue(result["journal_persisted"])
        record = read_system_change_record(result["journal_path"])
        self.assertEqual(record["operation"], "DISM_COMPONENT_CLEANUP")
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertFalse(record["details"]["reset_base_used"])
        self.assertTrue(verify_system_change_record(record)["verified"])

    @unittest.skipUnless(os.name == "nt", "Windows path semantics required")
    @patch("cdrivemaster.analysis.system_actions.os.name", "nt")
    def test_failure_persists_needs_review_journal(self):
        plan = build_component_cleanup_plan("/tmp")
        fake = Mock(return_value=Mock(returncode=5, stdout="", stderr="denied"))
        result = execute_component_cleanup(
            plan, confirmation=CONFIRM_TOKEN, runner=fake, admin_check=lambda: True
        )
        self.assertEqual(result["status"], "FAILED")
        record = read_system_change_record(result["journal_path"])
        self.assertEqual(record["status"], "FAILED")
        self.assertEqual(record["phase"], "NEEDS_REVIEW")
        self.assertTrue(verify_system_change_record(record)["verified"])

if __name__ == "__main__":
    unittest.main()
