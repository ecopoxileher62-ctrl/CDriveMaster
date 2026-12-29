import unittest
from types import SimpleNamespace
from cdrivemaster.analysis.component_store import analyze_component_store, _parse_dism_analysis

SAMPLE = """
Deployment Image Servicing and Management tool
Version: 10.0.22621.1
Component Store (WinSxS) information:
Windows Explorer Reported Size : 12.00 GB
Actual Size of Component Store : 8.50 GB
    Shared with Windows : 5.20 GB
    Backups and Disabled Features : 3.00 GB
    Cache and Temporary Data : 300.00 MB
Number of Reclaimable Packages : 12
Component Store Cleanup Recommended : Yes
"""

class ComponentStoreAnalysisTests(unittest.TestCase):
    def test_parse_analysis_fields(self):
        parsed=_parse_dism_analysis(SAMPLE)
        self.assertEqual(parsed["windows_explorer_size"],"12.00 GB")
        self.assertEqual(parsed["actual_size"],"8.50 GB")
        self.assertEqual(parsed["reclaimable_package_count"],12)
        self.assertTrue(parsed["cleanup_recommended"])

    def test_read_only_dism_command(self):
        calls=[]
        def runner(argv,**kwargs):
            calls.append((argv,kwargs))
            return SimpleNamespace(returncode=0,stdout=SAMPLE,stderr="")
        result=analyze_component_store(runner=runner,is_windows=True)
        self.assertEqual(result["status"],"SUCCEEDED")
        self.assertTrue(result["read_only"])
        self.assertFalse(result["cleanup_performed"])
        self.assertIn("/AnalyzeComponentStore",calls[0][0])
        self.assertNotIn("/StartComponentCleanup",calls[0][0])
        self.assertFalse(calls[0][1]["shell"])

    def test_non_windows_does_not_call_runner(self):
        def runner(*a,**k): raise AssertionError("must not run")
        result=analyze_component_store(runner=runner,is_windows=False)
        self.assertEqual(result["status"],"UNSUPPORTED_PLATFORM")
        self.assertFalse(result["execution_performed"])

    def test_command_failure_reported(self):
        result=analyze_component_store(
            runner=lambda *a,**k:SimpleNamespace(returncode=740,stdout="",stderr="requires elevation"),
            is_windows=True)
        self.assertEqual(result["status"],"FAILED")
        self.assertFalse(result["cleanup_performed"])

    def test_timeout_is_non_destructive(self):
        import subprocess
        def runner(*a,**k): raise subprocess.TimeoutExpired("dism",10)
        result=analyze_component_store(runner=runner,is_windows=True)
        self.assertEqual(result["status"],"TIMEOUT")
        self.assertFalse(result["cleanup_performed"])

    def test_unrecognized_locale_is_not_guessed(self):
        parsed=_parse_dism_analysis("Analyse du magasin de composants : données locales")
        self.assertNotIn("cleanup_recommended",parsed)
        self.assertNotIn("reclaimable_package_count",parsed)

if __name__=="__main__":unittest.main()
