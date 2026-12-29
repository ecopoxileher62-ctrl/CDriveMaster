import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.winre_integrity import (
    WINRE_GPT_TYPE, assess_winre_integrity, inspect_winre_integrity,
    parse_reagentc_info,
)

class WinREIntegrityTests(unittest.TestCase):
    def test_parse_english_enabled_and_location(self):
        raw=("Windows RE status: Enabled\n"
             "Windows RE location: \\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE")
        result=parse_reagentc_info(raw)
        self.assertEqual(result["status"],"ENABLED")
        self.assertIn("harddisk0",result["location"])
        self.assertTrue(result["parsed"])
    def test_parse_chinese_disabled(self):
        result=parse_reagentc_info("Windows RE 状态: Disabled\nWindows RE 位置:")
        self.assertEqual(result["status"],"DISABLED")
    def test_unknown_locale_stays_unknown(self):
        result=parse_reagentc_info("WinRE 状态未知")
        self.assertEqual(result["status"],"UNKNOWN")
        self.assertFalse(result["parsed"])
    def test_assessment_healthy_requires_image_found(self):
        parts=[{"type":"Recovery","gpt_type":WINRE_GPT_TYPE,"size_bytes":900*1024**2}]
        result=assess_winre_integrity({"status":"ENABLED","location":"device-path"},
                                      parts,{"status":"FOUND","length_bytes":10})
        self.assertEqual(result["health"],"HEALTHY")
        self.assertEqual(result["recovery_partition_count"],1)
        self.assertFalse(result["delete_recovery_partition_allowed"])
    def test_enabled_but_image_missing_is_attention(self):
        result=assess_winre_integrity({"status":"ENABLED","location":"x"},[],
                                      {"status":"MISSING"})
        self.assertEqual(result["health"],"ATTENTION")
    def test_disabled_does_not_mean_partition_can_be_deleted(self):
        result=assess_winre_integrity({"status":"DISABLED"},[],{"status":"NOT_CHECKED"})
        self.assertEqual(result["health"],"DISABLED")
        self.assertFalse(result["delete_recovery_partition_allowed"])
    def test_unknown_state_is_conservative(self):
        result=assess_winre_integrity({"status":"UNKNOWN"},[],None)
        self.assertEqual(result["health"],"UNKNOWN")
        self.assertTrue(result["read_only"])
    @patch("cdrivemaster.analysis.winre_integrity.os.name","posix")
    def test_non_windows_is_unsupported(self):
        result=inspect_winre_integrity()
        self.assertEqual(result["health"],"UNSUPPORTED_PLATFORM")
    @patch("cdrivemaster.analysis.winre_integrity.os.name","nt")
    def test_partition_query_failure_does_not_claim_healthy(self):
        calls=[SimpleNamespace(returncode=0,stdout="Windows RE status: Enabled\nWindows RE location: x",stderr=""),
               SimpleNamespace(returncode=5,stdout="",stderr="denied")]
        result=inspect_winre_integrity(runner=lambda *a,**k:calls.pop(0))
        self.assertEqual(result["health"],"UNKNOWN")
        self.assertEqual(result["partition_status"],"QUERY_FAILED")
        self.assertFalse(result["changes_made"])
    @patch("cdrivemaster.analysis.winre_integrity.os.name","nt")
    def test_partition_snapshot_and_unresolved_image_remain_unknown(self):
        payload='[{"DiskNumber":0,"PartitionNumber":4,"DriveLetter":null,"Type":"Recovery","GptType":"de94bba4-06d1-4d40-a16a-bfd50179d6ac","Size":943718400,"IsHidden":true,"IsReadOnly":false,"FileSystem":"NTFS","FileSystemLabel":"Windows RE tools"}]'
        calls=[SimpleNamespace(returncode=0,stdout="Windows RE status: Enabled\nWindows RE location: \\\\?\\GLOBALROOT\\device\\harddisk0\\partition4\\Recovery\\WindowsRE",stderr=""),
               SimpleNamespace(returncode=0,stdout=payload,stderr="")]
        result=inspect_winre_integrity(runner=lambda *a,**k:calls.pop(0))
        self.assertEqual(result["health"],"UNKNOWN")
        self.assertEqual(result["recovery_partition_count"],1)
        self.assertEqual(result["image_probe"]["status"],"NOT_CHECKED")
if __name__=="__main__": unittest.main()
