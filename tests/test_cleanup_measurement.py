import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cdrivemaster.analysis.cleanup_measurement import capture_free_space, compare_free_space


class CleanupMeasurementTests(unittest.TestCase):
    def test_measures_same_volume_net_free_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            values = iter([
                SimpleNamespace(total=1000, free=400),
                SimpleNamespace(total=1000, free=550),
            ])
            reader = lambda _path: next(values)
            before = capture_free_space(tmp, reader=reader)
            after = capture_free_space(tmp, reader=reader)
            result = compare_free_space(before, after)
            self.assertEqual(result["status"], "MEASURED")
            self.assertEqual(result["verified_free_space_delta_bytes"], 150)
            self.assertIn("后台程序", result["notice"])

    def test_refuses_to_compare_different_volumes(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "total_bytes": 100, "free_bytes": 20}
        after = {"status": "SUCCEEDED", "path": "D:/", "total_bytes": 100, "free_bytes": 40}
        result = compare_free_space(before, after)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["verified_free_space_delta_bytes"])

    def test_failed_measurement_is_not_reported_as_zero(self):
        result = compare_free_space({"status": "FAILED"}, {"status": "SUCCEEDED"})
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["verified_free_space_delta_bytes"])


if __name__ == "__main__":
    unittest.main()
