import json
import unittest
from types import SimpleNamespace
from cdrivemaster.analysis.restore_points import list_restore_points


class RestorePointInventoryTests(unittest.TestCase):
    def run_payload(self, payload):
        return list_restore_points(
            is_windows=True,
            runner=lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr=""),
        )

    def test_protection_enabled_is_not_inferred_from_nonempty_points(self):
        result = self.run_payload({"ProtectionEnabled": True, "ProtectionStatus": 1, "RestorePoints": []})
        self.assertEqual(result["status"], "OK")
        self.assertTrue(result["protection_enabled"])
        self.assertEqual(result["count"], 0)

    def test_protection_disabled_is_reported_even_when_points_exist(self):
        result = self.run_payload({"ProtectionEnabled": False, "ProtectionStatus": 0,
                                   "RestorePoints": [{"SequenceNumber": 1, "Description": "test"}]})
        self.assertFalse(result["protection_enabled"])
        self.assertEqual(result["protection_status"], "DISABLED")
        self.assertEqual(result["count"], 1)

    def test_legacy_array_response_does_not_guess_protection_state(self):
        result = self.run_payload([{"SequenceNumber": 1, "Description": "legacy"}])
        self.assertIsNone(result["protection_enabled"])
        self.assertEqual(result["protection_status"], "UNKNOWN")

    def test_empty_restore_points_with_enabled_protection(self):
        result = self.run_payload({"ProtectionEnabled": True, "RestorePoints": []})
        self.assertTrue(result["protection_enabled"])
        self.assertEqual(result["restore_points"], [])



    def test_empty_command_output_does_not_crash_or_guess_protection(self):
        result = list_restore_points(
            is_windows=True,
            runner=lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""),
        )
        self.assertIsNone(result["protection_enabled"])
        self.assertEqual(result["protection_status"], "UNKNOWN")
        self.assertEqual(result["count"], 0)

    def test_script_queries_system_restore_config_independently(self):
        calls = []
        def runner(argv, **kwargs):
            calls.append(argv[-1])
            return SimpleNamespace(returncode=0, stdout='{"ProtectionEnabled":true,"ProtectionStatus":1,"RestorePoints":[]}', stderr="")
        result = list_restore_points(is_windows=True, runner=runner)
        self.assertTrue(result["protection_enabled"])
        self.assertIn("SystemRestoreConfig", calls[0])
        self.assertIn("Get-ComputerRestorePoint", calls[0])


if __name__ == "__main__":
    unittest.main()
