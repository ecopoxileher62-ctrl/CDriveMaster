import unittest
from types import SimpleNamespace
from cdrivemaster.analysis.system_storage import build_system_storage_report

class SystemGovernanceExtendedTests(unittest.TestCase):
    def test_non_windows_returns_safe_unsupported_for_all_system_items(self):
        report = build_system_storage_report(is_windows=False, runner=lambda *a, **k: self.fail("no commands"))
        self.assertTrue(report["read_only"])
        for key in ("pagefile_settings", "shadow_copies", "restore_points", "winre", "hiberfil"):
            self.assertEqual(report[key]["status"], "UNSUPPORTED_PLATFORM")

    def test_queries_winre_restore_points_pagefile_policy_and_shadow_copies_read_only(self):
        calls = []
        def runner(argv, **kwargs):
            calls.append((argv, kwargs))
            joined = " ".join(argv)
            if "Win32_PageFileUsage" in joined:
                out = '[{"Name":"C:\\\\pagefile.sys","AllocatedBaseSize":4096,"CurrentUsage":300,"PeakUsage":600}]'
            elif "Win32_ComputerSystem" in joined:
                out = '{"AutomaticManagedPagefile":true,"PageFileSettings":[]}'
            elif "Get-ComputerRestorePoint" in joined:
                out = '[{"SequenceNumber":12,"Description":"Test restore point"}]'
            elif "reagentc.exe" in joined:
                out = "Windows RE status: Enabled\\nWindows RE location: \\\\?\\\\GLOBALROOT\\\\device\\\\harddisk0\\\\partition4"
            elif "Get-Partition" in joined:
                out = "[]"
            elif "list shadows" in joined:
                out = "Shadow Copy ID: {abc}"
            elif "list shadowstorage" in joined:
                out = "Used Shadow Copy Storage space: 1 GB"
            else:
                out = "Sleep states available"
            return SimpleNamespace(returncode=0, stdout=out, stderr="")
        report = build_system_storage_report(is_windows=True, runner=runner)
        self.assertEqual(report["pagefile_settings"]["automatic_managed"], True)
        self.assertEqual(len(report["restore_points"]["entries"]), 1)
        self.assertEqual(report["winre"]["status"], "SUCCEEDED")
        self.assertEqual(report["shadow_copies"]["status"], "SUCCEEDED")
        self.assertTrue(report["restore_safety"]["winre_must_be_preserved"])
        self.assertTrue(all(call[1]["shell"] is False for call in calls))
        commands = [" ".join(x[0]).casefold() for x in calls]
        forbidden = ("delete shadows", "resize shadowstorage", "hibernate off", "reagentc /disable", "reagentc /setreimage")
        self.assertFalse(any(any(bad in command for bad in forbidden) for command in commands))
        self.assertFalse(report["cleanup_performed"])
        self.assertFalse(report["execution_performed"])

    def test_parse_failures_are_not_reported_as_empty_restore_points(self):
        def runner(argv, **kwargs):
            joined = " ".join(argv)
            if "Get-ComputerRestorePoint" in joined:
                out = "not-json"
            elif "Win32_PageFileUsage" in joined:
                out = "[]"
            elif "Win32_ComputerSystem" in joined:
                out = "{}"
            else:
                out = "query output"
            return SimpleNamespace(returncode=0, stdout=out, stderr="")
        report = build_system_storage_report(is_windows=True, runner=runner)
        self.assertEqual(report["restore_points"]["status"], "PARSE_FAILED")
        self.assertEqual(report["restore_points"]["entries"], [])

if __name__ == "__main__":
    unittest.main()
