import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.vss_storage import inspect_vss_storage

VSS = "For volume: (C:)\\\\?\\Volume{abc}\nUsed Shadow Copy Storage space: 1.00 GB (1%)\nAllocated Shadow Copy Storage space: 2.00 GB (2%)\nMaximum Shadow Copy Storage space: 5.00 GB (5%)"

class VssProtectionFailClosedTests(unittest.TestCase):
    def test_partition_inventory_failure_marks_all_vss_volumes_unknown_and_not_reclaimable(self):
        def runner(argv, **kwargs):
            if "vssadmin" in argv[0].lower():
                return SimpleNamespace(returncode=0, stdout=VSS, stderr="")
            return SimpleNamespace(returncode=1, stdout="", stderr="partition query denied")
        result = inspect_vss_storage(is_windows=True, runner=runner)
        self.assertEqual(result["recovery_protection"]["inventory_status"], "UNKNOWN")
        self.assertTrue(result["volumes"][0]["protected"])
        self.assertFalse(result["volumes"][0]["reclaimable"])

    def test_verified_partition_inventory_allows_normal_volume_to_be_classified(self):
        def runner(argv, **kwargs):
            if "vssadmin" in argv[0].lower():
                return SimpleNamespace(returncode=0, stdout=VSS, stderr="")
            return SimpleNamespace(returncode=0, stdout=json.dumps([
                {"DiskNumber":0,"PartitionNumber":1,"DriveLetter":"C","Type":"Basic","Size":1000},
                {"DiskNumber":0,"PartitionNumber":2,"DriveLetter":None,"Type":"Basic","GptType":"{de94bba4-06d1-4d40-a16a-bfd50179d6ac}","IsHidden":True,"NoDefaultDriveLetter":True,"Size":500},
            ]), stderr="")
        result = inspect_vss_storage(is_windows=True, runner=runner)
        self.assertEqual(result["recovery_protection"]["inventory_status"], "VERIFIED")
        self.assertFalse(result["volumes"][0]["protected"])
        self.assertTrue(result["volumes"][0]["reclaimable"])
        self.assertEqual(len(result["recovery_protection"]["recovery_partitions"]), 1)
        self.assertTrue(result["recovery_protection"]["recovery_partitions"][0]["protected"])
        self.assertIn("no default drive letter", result["recovery_protection"]["recovery_partitions"][0]["protection_reasons"])

    def test_recovery_volume_with_drive_letter_is_never_reclaimable(self):
        def runner(argv, **kwargs):
            if "vssadmin" in argv[0].lower():
                return SimpleNamespace(returncode=0, stdout=VSS, stderr="")
            return SimpleNamespace(returncode=0, stdout=json.dumps([
                {"DiskNumber":0,"PartitionNumber":1,"DriveLetter":"C","Type":"Recovery","Size":1000},
            ]), stderr="")
        result = inspect_vss_storage(is_windows=True, runner=runner)
        self.assertTrue(result["volumes"][0]["protected"])
        self.assertFalse(result["volumes"][0]["reclaimable"])


if __name__ == "__main__":
    unittest.main()
