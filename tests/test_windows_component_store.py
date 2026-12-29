import unittest
from types import SimpleNamespace
from cdrivemaster.maintenance.windows_component_store import (
    analyze_component_store, run_component_store_cleanup, CONFIRM_TOKEN,
    ANALYZE_COMMAND, CLEANUP_COMMAND
)

class Disk:
    def __init__(self, free): self.free=free

class ComponentStoreTests(unittest.TestCase):
    def test_analysis_uses_read_only_dism_command(self):
        calls=[]
        def runner(cmd, **kwargs):
            calls.append((cmd,kwargs))
            return SimpleNamespace(returncode=0,stdout="Component Store Cleanup Recommended : Yes",stderr="")
        report=analyze_component_store(runner=runner,is_windows=True,admin_check=lambda:True,
            free_space_reader=lambda _:Disk(1000))
        self.assertEqual(report["status"],"ANALYZED")
        self.assertEqual(calls[0][0],ANALYZE_COMMAND)
        self.assertFalse(report["cleanup_executed"])
        self.assertFalse(calls[0][1]["shell"])

    def test_analysis_requires_admin_and_windows(self):
        with self.assertRaises(PermissionError):
            analyze_component_store(is_windows=True,admin_check=lambda:False)
        with self.assertRaises(OSError):
            analyze_component_store(is_windows=False,admin_check=lambda:True)

    def test_cleanup_requires_explicit_confirmation(self):
        with self.assertRaises(PermissionError):
            run_component_store_cleanup(confirmation="",is_windows=True,admin_check=lambda:True)

    def test_cleanup_uses_standard_command_without_resetbase(self):
        calls=[]
        def runner(cmd, **kwargs):
            calls.append(cmd)
            return SimpleNamespace(returncode=0,stdout="The operation completed successfully.",stderr="")
        report=run_component_store_cleanup(confirmation=CONFIRM_TOKEN,runner=runner,
            is_windows=True,admin_check=lambda:True,free_space_reader=lambda _:Disk(2000))
        self.assertEqual(report["status"],"SUCCEEDED")
        self.assertEqual(calls[0],CLEANUP_COMMAND)
        self.assertNotIn("/ResetBase",calls[0])
        self.assertFalse(report["reset_base_used"])

    def test_cleanup_failure_is_not_reported_as_success(self):
        def runner(cmd, **kwargs):
            return SimpleNamespace(returncode=5,stdout="",stderr="Access denied")
        report=run_component_store_cleanup(confirmation=CONFIRM_TOKEN,runner=runner,
            is_windows=True,admin_check=lambda:True,free_space_reader=lambda _:Disk(1000))
        self.assertEqual(report["status"],"FAILED")
        self.assertEqual(report["returncode"],5)

    def test_measures_volume_delta(self):
        values=iter([100,145])
        report=run_component_store_cleanup(confirmation=CONFIRM_TOKEN,
            runner=lambda cmd,**kw:SimpleNamespace(returncode=0,stdout="",stderr=""),
            is_windows=True,admin_check=lambda:True,
            free_space_reader=lambda _:Disk(next(values)))
        self.assertEqual(report["measured_net_free_delta_bytes"],45)

if __name__=="__main__": unittest.main()
