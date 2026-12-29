import unittest
from unittest.mock import patch
from cdrivemaster.analysis.providers import _run_readonly

class ProviderTests(unittest.TestCase):
    @patch("cdrivemaster.analysis.providers.shutil.which", return_value=None)
    def test_missing_tool_is_reported_without_execution(self, _):
        result = _run_readonly("npm", ["npm", "config", "get", "cache"])
        self.assertFalse(result["available"])
        self.assertIn("未安装", result["status"])

    @patch("cdrivemaster.analysis.providers.shutil.which", return_value="C:/fake/npm.exe")
    @patch("cdrivemaster.analysis.providers.subprocess.run")
    def test_command_runs_without_shell(self, run, _):
        run.return_value.returncode = 0
        run.return_value.stdout = "C:/Users/test/AppData/Local/npm-cache"
        run.return_value.stderr = ""
        result = _run_readonly("npm", ["npm", "config", "get", "cache"])
        self.assertTrue(result["read_only"])
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertEqual(result["exit_code"], 0)

if __name__ == "__main__":
    unittest.main()
