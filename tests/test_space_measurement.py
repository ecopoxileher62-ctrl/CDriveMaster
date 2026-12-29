import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from cdrivemaster.analysis.space_measurement import (
    capture_volume_snapshot, compare_volume_snapshots
)


class VolumeSpaceMeasurementTests(unittest.TestCase):
    def test_capture_snapshot_reports_volume_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = capture_volume_snapshot(tmp)
            self.assertEqual(result["status"], "SUCCEEDED")
            self.assertGreater(result["total_bytes"], 0)
            self.assertGreaterEqual(result["free_bytes"], 0)

    def test_positive_delta_is_measured_not_attributed(self):
        before = {"status": "SUCCEEDED", "total_bytes": 1000, "free_bytes": 100}
        after = {"status": "SUCCEEDED", "total_bytes": 1000, "free_bytes": 250}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(result["verified_free_space_delta_bytes"], 150)
        self.assertIn("不等同于清理操作单独造成", result["notice"])

    def test_negative_delta_is_preserved(self):
        before = {"status": "SUCCEEDED", "total_bytes": 1000, "free_bytes": 300}
        after = {"status": "SUCCEEDED", "total_bytes": 1000, "free_bytes": 250}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["verified_free_space_delta_bytes"], -50)

    def test_failed_snapshot_is_unverified(self):
        result = compare_volume_snapshots({"status": "FAILED"}, {"status": "SUCCEEDED"})
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["verified_free_space_delta_bytes"])

    def test_volume_capacity_change_is_unverified(self):
        before = {"status": "SUCCEEDED", "total_bytes": 1000, "free_bytes": 100}
        after = {"status": "SUCCEEDED", "total_bytes": 2000, "free_bytes": 200}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["status"], "UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
