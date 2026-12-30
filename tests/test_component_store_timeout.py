import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdrivemaster.analysis import component_store


class ComponentStoreTimeoutTests(unittest.TestCase):
    def test_read_only_analysis_uses_a_short_timeout(self):
        import inspect

        signature = inspect.signature(component_store.analyze_component_store)
        self.assertLessEqual(signature.parameters["timeout"].default, 300)

    def test_timeout_is_reported_as_timeout(self):
        def runner(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 1))

        result = component_store.analyze_component_store(runner=runner, is_windows=True)
        self.assertEqual(result["status"], "TIMEOUT")
        self.assertTrue(result["read_only"])
        self.assertFalse(result["cleanup_performed"])
        self.assertIn("超时", result["notice"])

    def test_non_windows_is_unsupported(self):
        result = component_store.analyze_component_store(is_windows=False)
        self.assertEqual(result["status"], "UNSUPPORTED_PLATFORM")
        self.assertFalse(result["execution_performed"])


if __name__ == "__main__":
    unittest.main()
