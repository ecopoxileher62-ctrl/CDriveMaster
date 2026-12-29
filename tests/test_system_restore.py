import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.system_restore import (
    CONFIRM_TOKEN, build_restore_point_plan, create_restore_point
)

class RestorePointTests(unittest.TestCase):
    def test_plan_is_read_only_and_does_not_enable_protection(self):
        plan = build_restore_point_plan(is_windows=True)
        self.assertTrue(plan["read_only"])
        self.assertTrue(plan["execution_enabled"])
        self.assertIn("不会擅自开启", " ".join(plan["limitations"]))

    def test_non_windows_is_not_supported(self):
        plan = build_restore_point_plan(is_windows=False)
        self.assertFalse(plan["supported"])
        with self.assertRaises(ValueError):
            create_restore_point(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: True)

    @patch("cdrivemaster.analysis.system_restore.os.name", "nt")
    def test_exact_confirmation_required(self):
        with self.assertRaises(PermissionError):
            create_restore_point(build_restore_point_plan(is_windows=True),
                                 confirmation="yes", admin_check=lambda: True)

    @patch("cdrivemaster.analysis.system_restore.os.name", "nt")
    def test_admin_required(self):
        with self.assertRaises(PermissionError):
            create_restore_point(build_restore_point_plan(is_windows=True),
                                 confirmation=CONFIRM_TOKEN, admin_check=lambda: False)

    @patch("cdrivemaster.analysis.system_restore.os.name", "nt")
    def test_fixed_powershell_command_no_shell_and_no_deletion(self):
        fake = lambda argv, **kwargs: SimpleNamespace(returncode=0, stdout='{"SequenceNumber":9}', stderr="")
        result = create_restore_point(build_restore_point_plan(is_windows=True),
                                       confirmation=CONFIRM_TOKEN, runner=fake,
                                       admin_check=lambda: True)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["old_restore_points_deleted"], 0)
        self.assertFalse(result["system_protection_changed"])
        self.assertFalse(result["shell"] is not False)

    @patch("cdrivemaster.analysis.system_restore.os.name", "nt")
    def test_failed_windows_command_is_not_reported_as_success(self):
        fake = lambda argv, **kwargs: SimpleNamespace(returncode=5, stdout="", stderr="System protection disabled")
        result = create_restore_point(build_restore_point_plan(is_windows=True),
                                       confirmation=CONFIRM_TOKEN, runner=fake,
                                       admin_check=lambda: True)
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["exit_code"], 5)


    @patch("cdrivemaster.analysis.system_restore.os.name", "nt")
    def test_zero_exit_without_restore_point_sequence_is_unverified(self):
        fake = lambda argv, **kwargs: SimpleNamespace(returncode=0, stdout="{}", stderr="")
        result = create_restore_point(build_restore_point_plan(is_windows=True),
                                       confirmation=CONFIRM_TOKEN, runner=fake,
                                       admin_check=lambda: True)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["restore_point"])
        self.assertTrue(result["journal_persisted"])

if __name__ == "__main__":
    unittest.main()
