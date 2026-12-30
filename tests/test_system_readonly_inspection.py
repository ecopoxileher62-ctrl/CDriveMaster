import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdrivemaster.analysis import restore_points, vss_storage


class FakeCompleted:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class RestorePointInventoryTests(unittest.TestCase):
    def test_non_windows_is_reported_as_unsupported(self):
        result = restore_points.list_restore_points(is_windows=False)
        self.assertFalse(result["supported"])
        self.assertEqual(result["restore_points"], [])

    def test_restore_points_are_listed_without_changes(self):
        payload = json.dumps([
            {"SequenceNumber": 42, "Description": "CDM test", "CreationTime": "2026-12-30 10:00:00",
             "RestorePointType": "MODIFY_SETTINGS"},
        ])
        calls = []

        def runner(cmd, **kwargs):
            calls.append(cmd)
            return FakeCompleted(0, payload)

        result = restore_points.list_restore_points(runner=runner, is_windows=True)
        self.assertTrue(result["read_only"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["restore_points"][0]["sequence_number"], 42)
        self.assertFalse(result["deletion_supported_by_tool"])
        self.assertTrue(calls)
        self.assertIn("Get-ComputerRestorePoint", calls[0][-1])

    def test_disabled_system_protection_is_reported(self):
        def runner(cmd, **kwargs):
            return FakeCompleted(1, "", "System protection is disabled on this system")

        result = restore_points.list_restore_points(runner=runner, is_windows=True)
        self.assertEqual(result["count"], 0)
        self.assertFalse(result["protection_enabled"])
        self.assertTrue(result["system_protection_disabled"])
        self.assertIn("系统保护", result["notice"])

    def test_timeout_is_not_reported_as_success(self):
        def runner(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1)

        result = restore_points.list_restore_points(runner=runner, is_windows=True)
        self.assertEqual(result["status"], "TIMEOUT")
        self.assertEqual(result["count"], 0)


class VssStorageInspectionTests(unittest.TestCase):
    SAMPLE = (
        "卷影副本存储关联\n"
        "   卷: (D:)\\\\?\\Volume{6149d45f-1a1c-4b72-a6d0-b827628525d7}\\\n"
        "   卷影副本存储卷: (D:)\\\\?\\Volume{6149d45f-1a1c-4b72-a6d0-b827628525d7}\\\n"
        "   已用卷影副本存储空间: 1 GB (1%)\n"
        "   分配 的卷影副本存储空间: 2 GB (2%)\n"
        "   最大卷影副本存储空间: 150 GB (10%)\n"
    )
    SAMPLE_EN = (
        "Shadow Copy Storage Associations\n"
        "   Volume: (E:)" + "\\\\?\\Volume{66d3ed51-bad1-4451-b4b1-adcb32a02bf6}\\\n"
        "   Used Shadow Copy Storage space: 512 MB (0%)\n"
        "   Allocated Shadow Copy Storage space: 1 GB (1%)\n"
        "   Maximum Shadow Copy Storage space: 129 GB (10%)\n"
    )

    def test_chinese_output_is_parsed(self):
        volumes = vss_storage.parse_shadowstorage_output(self.SAMPLE)
        self.assertEqual(len(volumes), 1)
        volume = volumes[0]
        self.assertEqual(volume["drive"], "D:")
        self.assertEqual(volume["used_bytes"], 1024 ** 3)
        self.assertEqual(volume["allocated_bytes"], 2 * 1024 ** 3)
        self.assertEqual(volume["maximum_bytes"], 150 * 1024 ** 3)
        self.assertEqual(volume["maximum_percent"], 10.0)

    def test_english_output_is_parsed(self):
        volumes = vss_storage.parse_shadowstorage_output(self.SAMPLE_EN)
        self.assertEqual(volumes[0]["drive"], "E:")
        self.assertEqual(volumes[0]["used_bytes"], 512 * 1024 ** 2)
        self.assertEqual(volumes[0]["maximum_bytes"], 129 * 1024 ** 3)

    def test_recovery_partitions_are_never_offered_for_cleanup(self):
        def runner(cmd, **kwargs):
            if cmd[0].lower().endswith("vssadmin.exe"):
                return FakeCompleted(0, self.SAMPLE)
            payload = json.dumps([
                {"DiskNumber": 0, "PartitionNumber": 1, "DriveLetter": "D:", "Type": "Recovery", "Size": 500},
                {"DiskNumber": 0, "PartitionNumber": 2, "DriveLetter": "C:", "Type": "Basic", "Size": 100},
            ])
            return FakeCompleted(0, payload)

        result = vss_storage.inspect_vss_storage(runner=runner, is_windows=True)
        volume = result["volumes"][0]
        self.assertTrue(volume["recovery_partition"])
        self.assertTrue(volume["protected"])
        self.assertFalse(volume["reclaimable"])
        self.assertIn("D:", result["recovery_protection"]["protected_drives"])
        self.assertFalse(result["retention_policy"]["action"].startswith("建议通过系统保护界面删除旧版本"))

    def test_regular_volume_is_reported_with_usage(self):
        def runner(cmd, **kwargs):
            if cmd[0].lower().endswith("vssadmin.exe"):
                return FakeCompleted(0, self.SAMPLE)
            return FakeCompleted(0, json.dumps([{"DriveLetter": "C", "Type": "Basic"}]))

        result = vss_storage.inspect_vss_storage(runner=runner, is_windows=True)
        volume = result["volumes"][0]
        self.assertFalse(volume["protected"])
        self.assertEqual(result["totals"]["used_bytes"], 1024 ** 3)
        self.assertTrue(result["risks"])

    def test_non_windows_is_unsupported(self):
        result = vss_storage.inspect_vss_storage(is_windows=False)
        self.assertFalse(result["supported"])
        self.assertEqual(result["volumes"], [])


if __name__ == "__main__":
    unittest.main()
