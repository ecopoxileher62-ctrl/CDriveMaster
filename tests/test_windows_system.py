import unittest
from unittest.mock import patch
from cdrivemaster.analysis.windows_system import _run_query, analyze_windows_system

class WindowsSystemDiagnosticsTests(unittest.TestCase):
    @patch("cdrivemaster.analysis.windows_system.os.name", "nt")
    @patch("cdrivemaster.analysis.windows_system.shutil.which", return_value=None)
    def test_missing_command_is_reported(self, _):
        result = _run_query("test", ["dism.exe", "/AnalyzeComponentStore"])
        self.assertEqual(result["status"], "TOOL_NOT_FOUND")
        self.assertTrue(result["read_only"])

    @patch("cdrivemaster.analysis.windows_system.os.name", "posix")
    def test_non_windows_is_safe_noop(self):
        result = _run_query("test", ["dism.exe", "/AnalyzeComponentStore"])
        self.assertEqual(result["status"], "UNSUPPORTED_PLATFORM")

    @patch("cdrivemaster.analysis.windows_system.shutil.which", return_value=None)
    def test_system_report_is_read_only(self, _):
        result = analyze_windows_system("/nonexistent")
        self.assertTrue(result["read_only"])
        self.assertEqual(result["forbidden_operations_performed"], [])
        self.assertEqual(len(result["diagnostics"]), 5)
        self.assertTrue(all(row["read_only"] for row in result["diagnostics"]))

if __name__ == "__main__":
    unittest.main()
