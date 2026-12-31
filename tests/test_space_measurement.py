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
            self.assertIsInstance(result["volume_device"], int)
            self.assertGreater(result["total_bytes"], 0)
            self.assertGreaterEqual(result["free_bytes"], 0)

    def test_positive_delta_is_measured_not_attributed(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 1000, "free_bytes": 100}
        after = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 1000, "free_bytes": 250}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["status"], "MEASURED")
        self.assertEqual(result["verified_free_space_delta_bytes"], 150)
        self.assertIn("不等同于清理操作单独造成", result["notice"])

    def test_negative_delta_is_preserved(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 1000, "free_bytes": 300}
        after = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 1000, "free_bytes": 250}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["verified_free_space_delta_bytes"], -50)

    def test_failed_snapshot_is_unverified(self):
        result = compare_volume_snapshots({"status": "FAILED"}, {"status": "SUCCEEDED"})
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["verified_free_space_delta_bytes"])

    def test_volume_capacity_change_is_unverified(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 1000, "free_bytes": 100}
        after = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1, "total_bytes": 2000, "free_bytes": 200}
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_equal_capacity_different_targets_are_unverified(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1,
                  "total_bytes": 1000, "free_bytes": 100}
        after = dict(before, path="D:/", free_bytes=300)
        result = compare_volume_snapshots(before, after)
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertIsNone(result["verified_free_space_delta_bytes"])

    def test_same_path_replaced_volume_is_unverified(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1,
                  "total_bytes": 1000, "free_bytes": 100}
        result = compare_volume_snapshots(before, dict(before, volume_device=2))
        self.assertEqual(result["status"], "UNVERIFIED")

    def test_missing_or_invalid_snapshot_fields_are_unverified(self):
        before = {"status": "SUCCEEDED", "path": "C:/", "volume_device": 1,
                  "total_bytes": 1000, "free_bytes": 100}
        for changes in ({"path": ""}, {"volume_device": None}, {"free_bytes": -1},
                        {"free_bytes": 1001}, {"free_bytes": True}, {"total_bytes": 0}):
            with self.subTest(changes=changes):
                result = compare_volume_snapshots(before, dict(before, **changes))
                self.assertEqual(result["status"], "UNVERIFIED")
                self.assertIsNone(result["verified_free_space_delta_bytes"])


if __name__ == "__main__":
    unittest.main()
