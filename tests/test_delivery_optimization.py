import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from cdrivemaster.maintenance.delivery_optimization import (
    clear_delivery_optimization_cache, CONFIRM_TOKEN, POWERSHELL_SCRIPT
)

class Disk:
    def __init__(self, free): self.free=free

class DeliveryOptimizationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        journal_patch = patch("cdrivemaster.system_change_journal._journal_directory", return_value=tmp.name)
        journal_patch.start()
        self.addCleanup(journal_patch.stop)

    def test_requires_confirmation(self):
        with self.assertRaises(PermissionError):
            clear_delivery_optimization_cache(is_windows=True,admin_check=lambda:True)

    def test_rejects_non_windows(self):
        with self.assertRaises(OSError):
            clear_delivery_optimization_cache(confirmation=CONFIRM_TOKEN,is_windows=False,
                                               admin_check=lambda:True)

    def test_requires_admin(self):
        with self.assertRaises(PermissionError):
            clear_delivery_optimization_cache(confirmation=CONFIRM_TOKEN,is_windows=True,
                                               admin_check=lambda:False)

    def test_uses_official_cmdlet_and_no_shell(self):
        calls=[]
        def runner(cmd,**kwargs):
            calls.append((cmd,kwargs))
            return SimpleNamespace(returncode=0,stdout="DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED",stderr="")
        report=clear_delivery_optimization_cache(
            confirmation=CONFIRM_TOKEN,runner=runner,executable="powershell.exe",
            is_windows=True,admin_check=lambda:True,free_space_reader=lambda _:Disk(1000))
        self.assertEqual(report["status"],"SUCCEEDED")
        self.assertIn("Delete-DeliveryOptimizationCache -Force",calls[0][0][-1])
        self.assertFalse(calls[0][1]["shell"])
        self.assertFalse(report["personal_files_touched"])

    def test_success_marker_required(self):
        report=clear_delivery_optimization_cache(
            confirmation=CONFIRM_TOKEN,
            runner=lambda *a,**k:SimpleNamespace(returncode=0,stdout="some other output",stderr=""),
            executable="powershell.exe",is_windows=True,admin_check=lambda:True,
            free_space_reader=lambda _:Disk(1000))
        self.assertEqual(report["status"],"FAILED")

    def test_nonzero_exit_is_failure(self):
        report=clear_delivery_optimization_cache(
            confirmation=CONFIRM_TOKEN,
            runner=lambda *a,**k:SimpleNamespace(returncode=1,stdout="",stderr="cmdlet failed"),
            executable="powershell.exe",is_windows=True,admin_check=lambda:True,
            free_space_reader=lambda _:Disk(1000))
        self.assertEqual(report["status"],"FAILED")

    def test_measures_volume_delta(self):
        values=iter([100,180])
        report=clear_delivery_optimization_cache(
            confirmation=CONFIRM_TOKEN,
            runner=lambda *a,**k:SimpleNamespace(returncode=0,stdout="DELIVERY_OPTIMIZATION_CACHE_CLEAR_COMPLETED",stderr=""),
            executable="powershell.exe",is_windows=True,admin_check=lambda:True,
            free_space_reader=lambda _:Disk(next(values)))
        self.assertEqual(report["measured_net_free_delta_bytes"],80)

    def test_timeout_is_reported_without_claiming_success(self):
        def runner(*a,**k): raise TimeoutError("timeout")
        result=clear_delivery_optimization_cache(
            confirmation=CONFIRM_TOKEN,runner=runner,executable="powershell.exe",
            is_windows=True,admin_check=lambda:True,free_space_reader=lambda _:Disk(1000))
        self.assertEqual(result["status"],"TIMEOUT_OR_STILL_RUNNING")
        self.assertIsNone(result["measured_net_free_delta_bytes"])

if __name__=="__main__": unittest.main()
