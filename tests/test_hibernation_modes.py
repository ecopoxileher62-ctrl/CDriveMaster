import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.hibernation import (
    HIBERNATION_MODE_CONFIRM_TOKEN, build_hibernation_mode_plan,
    execute_hibernation_mode_change,
)

class HibernationModeTests(unittest.TestCase):
    def test_full_and_reduced_plans_are_distinct_and_read_only(self):
        full=build_hibernation_mode_plan("full","/tmp")
        reduced=build_hibernation_mode_plan("reduced","/tmp")
        self.assertEqual(full["mode"],"full")
        self.assertEqual(reduced["mode"],"reduced")
        self.assertTrue(full["reversible"])
        self.assertTrue(reduced["reversible"])
        self.assertIsNone(full["estimated_reclaim_bytes"])
        self.assertNotEqual(full["impact"],reduced["impact"])

    def test_rejects_unknown_mode_and_off_alias(self):
        for mode in ("off","disabled","custom"):
            with self.assertRaises(ValueError):
                build_hibernation_mode_plan(mode)

    def test_confirmation_and_platform_guards(self):
        plan=build_hibernation_mode_plan("reduced","/tmp")
        with self.assertRaises(PermissionError):
            execute_hibernation_mode_change(plan,confirmation="yes")
        with patch("cdrivemaster.analysis.hibernation._is_windows",return_value=False):
            with self.assertRaises(OSError):
                execute_hibernation_mode_change(plan,confirmation=HIBERNATION_MODE_CONFIRM_TOKEN,
                                                admin_check=lambda:True)

    @patch("cdrivemaster.analysis.hibernation._is_windows",return_value=True)
    @patch("cdrivemaster.analysis.hibernation.shutil.disk_usage")
    def test_full_mode_uses_powercfg_type_and_measures_volume_delta(self,disk_usage,_platform):
        disk_usage.side_effect=[SimpleNamespace(free=10000),SimpleNamespace(free=12000)]
        calls=[]
        def fake(argv,**kwargs):
            calls.append((argv,kwargs))
            return SimpleNamespace(returncode=0,stdout="ok",stderr="")
        result=execute_hibernation_mode_change(
            build_hibernation_mode_plan("full","/tmp"),
            confirmation=HIBERNATION_MODE_CONFIRM_TOKEN,runner=fake,
            admin_check=lambda:True,root="/tmp")
        self.assertEqual(result["status"],"SUCCEEDED")
        self.assertEqual(result["actual_free_space_delta_bytes"],2000)
        self.assertEqual(calls[0][0][-3:],["/hibernate","/type","full"])
        self.assertFalse(calls[0][1]["shell"])
        self.assertFalse(result["hibernation_disabled"])

    @patch("cdrivemaster.analysis.hibernation._is_windows",return_value=True)
    @patch("cdrivemaster.analysis.hibernation.shutil.disk_usage")
    def test_reduced_mode_failure_not_success(self,disk_usage,_platform):
        disk_usage.side_effect=[SimpleNamespace(free=100),SimpleNamespace(free=100)]
        fake=lambda *a,**kw:SimpleNamespace(returncode=1,stdout="",stderr="unsupported")
        result=execute_hibernation_mode_change(
            build_hibernation_mode_plan("reduced","/tmp"),
            confirmation=HIBERNATION_MODE_CONFIRM_TOKEN,runner=fake,
            admin_check=lambda:True,root="/tmp")
        self.assertEqual(result["status"],"FAILED")

if __name__=="__main__": unittest.main()
