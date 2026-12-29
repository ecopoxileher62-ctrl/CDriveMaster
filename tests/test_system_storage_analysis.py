import json
import unittest
from types import SimpleNamespace
from cdrivemaster.analysis.system_storage import build_system_storage_report, _parse_pagefile_json


class SystemStorageAnalysisTests(unittest.TestCase):
    def test_pagefile_parser(self):
        rows=_parse_pagefile_json(json.dumps({
            "Name":"C:\\\\pagefile.sys","AllocatedBaseSize":8192,
            "CurrentUsage":1024,"PeakUsage":2048
        }))
        self.assertEqual(rows[0]["allocated_base_size_mb"],8192)
        self.assertEqual(rows[0]["current_usage_mb"],1024)

    def test_pagefile_parser_accepts_multiple_entries(self):
        rows=_parse_pagefile_json(json.dumps([
            {"Name":"C:\\\\pagefile.sys","AllocatedBaseSize":4096},
            {"Name":"D:\\\\pagefile.sys","AllocatedBaseSize":2048}
        ]))
        self.assertEqual(len(rows),2)
        self.assertEqual(sum(x["allocated_base_size_mb"] for x in rows),6144)

    def test_non_windows_does_not_run_commands(self):
        def runner(*a,**k): raise AssertionError("must not execute")
        result=build_system_storage_report(is_windows=False,runner=runner)
        self.assertTrue(result["read_only"])
        self.assertEqual(result["pagefile"]["status"],"UNSUPPORTED_PLATFORM")

    def test_runs_only_readonly_queries(self):
        calls=[]
        def runner(argv,**kwargs):
            calls.append((argv,kwargs))
            if "powershell.exe" in argv[0]:
                return SimpleNamespace(returncode=0,stdout='{"Name":"C:\\\\pagefile.sys","AllocatedBaseSize":4096,"CurrentUsage":500,"PeakUsage":900}',stderr="")
            if "powercfg.exe" in argv[0]:
                return SimpleNamespace(returncode=0,stdout="The following sleep states are available",stderr="")
            return SimpleNamespace(returncode=0,stdout="Used Shadow Copy Storage space: 1 GB",stderr="")
        result=build_system_storage_report(is_windows=True,runner=runner)
        self.assertEqual(result["pagefile"]["total_allocated_mb"],4096)
        self.assertEqual(result["hibernation"]["status"],"SUCCEEDED")
        self.assertEqual(result["shadow_storage"]["status"],"SUCCEEDED")
        self.assertTrue(all(call[1]["shell"] is False for call in calls))
        flat=" ".join(" ".join(x[0]) for x in calls).casefold()
        self.assertNotIn("delete",flat)
        self.assertNotIn("resize",flat)
        self.assertNotIn("off",flat)

    def test_command_failure_is_reported_not_guessed(self):
        def runner(*a,**k):
            return SimpleNamespace(returncode=1,stdout="",stderr="access denied")
        result=build_system_storage_report(is_windows=True,runner=runner)
        self.assertEqual(result["pagefile"]["status"],"FAILED")
        self.assertEqual(result["hibernation"]["status"],"FAILED")
        self.assertEqual(result["shadow_storage"]["status"],"FAILED")
        self.assertFalse(result["cleanup_performed"])

if __name__=="__main__":unittest.main()
