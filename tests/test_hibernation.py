import os
import tempfile
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from cdrivemaster.analysis.hibernation import (
    CONFIRM_TOKEN, build_hibernation_plan, execute_hibernation_change
)

class HibernationTests(unittest.TestCase):
    def test_plan_reports_file_size_without_modifying(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "hiberfil.sys"
            p.write_bytes(b"x" * 1234)
            plan = build_hibernation_plan(t)
            self.assertEqual(plan["hiberfil_size_bytes"], 1234)
            self.assertFalse(plan["execution_enabled"])
            self.assertEqual(plan["estimated_reclaim_bytes"], 1234)

    def test_confirmation_required(self):
        plan = build_hibernation_plan("/tmp")
        with self.assertRaises(PermissionError):
            execute_hibernation_change(plan, confirmation="yes")

    @patch("cdrivemaster.analysis.hibernation._is_windows", return_value=False)
    def test_non_windows_blocked(self, _mock_platform):
        plan = build_hibernation_plan("/tmp")
        with self.assertRaises(OSError):
            execute_hibernation_change(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: True)

    @patch("cdrivemaster.analysis.hibernation._is_windows", return_value=True)
    @patch("cdrivemaster.analysis.hibernation.shutil.disk_usage")
    def test_fixed_powercfg_command_and_measurement(self, disk_usage, _mock_platform):
        disk_usage.side_effect = [Mock(free=1000), Mock(free=2200)]
        fake = Mock(return_value=Mock(returncode=0, stdout="ok", stderr=""))
        plan = build_hibernation_plan("/tmp")
        result = execute_hibernation_change(
            plan, confirmation=CONFIRM_TOKEN, runner=fake,
            admin_check=lambda: True, root="/tmp"
        )
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["actual_free_space_delta_bytes"], 1200)
        args, kwargs = fake.call_args
        self.assertEqual(args[0][-2:], ["/hibernate", "off"])
        self.assertFalse(kwargs["shell"])

    @patch("cdrivemaster.analysis.hibernation._is_windows", return_value=True)
    def test_admin_required(self, _mock_platform):
        plan = build_hibernation_plan("/tmp")
        with self.assertRaises(PermissionError):
            execute_hibernation_change(plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: False)


    @patch("cdrivemaster.analysis.hibernation._is_windows", return_value=True)
    @patch("cdrivemaster.analysis.hibernation.shutil.disk_usage")
    def test_success_persists_before_and_after_state(self, disk_usage, _platform):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "cdrivemaster.system_change_journal._journal_directory",
            return_value=tmp,
        ):
            disk_usage.side_effect = [Mock(free=5000), Mock(free=7000)]
            fake = Mock(return_value=Mock(returncode=0, stdout="ok", stderr=""))
            result = execute_hibernation_change(
                build_hibernation_plan(tmp), confirmation=CONFIRM_TOKEN,
                runner=fake, admin_check=lambda: True, root=tmp,
            )
            self.assertTrue(result["journal_persisted"])
            import json
            record = json.loads(Path(result["journal_path"]).read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "SUCCEEDED")
            self.assertEqual(record["before"]["free_bytes"], 5000)
            self.assertEqual(record["after"]["free_bytes"], 7000)

if __name__ == "__main__":
    unittest.main()
