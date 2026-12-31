import json
import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.migration.pagefile import (
    CONFIRM_TOKEN, build_pagefile_migration_plan, execute_pagefile_migration,
)

GOOD = {"drive": "D:", "drive_type": 3, "filesystem": "NTFS", "free_bytes": 80 * 1024**3, "volume_serial_number": "A1B2C3D4"}


class PagefileSnapshotPersistenceTests(unittest.TestCase):
    def plan(self):
        return build_pagefile_migration_plan(
            destination=GOOD, target_max_mb=8192, target_initial_mb=4096,
            current_pagefiles=[{"name": "C:\\\\pagefile.sys", "initial_size_mb": 1024}],
            crash_dump_mode="AUTOMATIC", is_windows=True,
        )

    def run_in_temp(self, fake, journal_patch=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patches = [
            patch("cdrivemaster.migration.pagefile.os.path.expanduser", return_value=tmp.name),
            patch("cdrivemaster.system_change_journal._journal_directory", return_value=os.path.join(tmp.name, "journal")),
        ]
        if journal_patch is not None:
            patches.append(journal_patch)
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return execute_pagefile_migration(
            self.plan(), confirmation=CONFIRM_TOKEN, runner=fake, admin_check=lambda: True,
            destination_inspector=lambda drive: GOOD, current_system_drive="C:",
        )

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_snapshot_path_is_passed_before_configuration_and_reported(self):
        calls = []
        def fake(argv, **kwargs):
            calls.append(kwargs)
            snapshot = kwargs["env"]["CDM_SNAPSHOT_PATH"]
            with open(snapshot, "w", encoding="utf-8") as stream:
                stream.write(json.dumps({
                    "Schema": "cdrivemaster.pagefile-prechange-snapshot.v1",
                    "AutomaticManagedPagefile": True,
                    "Settings": [{"Name": "C:\\\\pagefile.sys", "InitialSize": 1024, "MaximumSize": 4096}],
                }))
            return SimpleNamespace(returncode=0, stdout='{"Status":"CONFIGURED"}', stderr="")
        result = self.run_in_temp(fake)
        self.assertEqual(result["status"], "CONFIGURED_REBOOT_REQUIRED")
        self.assertTrue(result["journal_persisted"])
        self.assertTrue(result["prechange_snapshot_persisted"])
        self.assertTrue(os.path.isfile(result["prechange_snapshot_path"]))
        self.assertIn("CDM_SNAPSHOT_PATH", calls[0]["env"])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_failed_operation_keeps_prechange_snapshot(self):
        def fake(argv, **kwargs):
            with open(kwargs["env"]["CDM_SNAPSHOT_PATH"], "w", encoding="utf-8") as stream:
                stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
            return SimpleNamespace(returncode=1, stdout="", stderr="WMI failed")
        result = self.run_in_temp(fake)
        self.assertEqual(result["status"], "FAILED")
        self.assertTrue(result["journal_persisted"])
        self.assertTrue(result["prechange_snapshot_persisted"])
        self.assertTrue(os.path.isfile(result["prechange_snapshot_path"]))

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_timeout_reports_snapshot_path_and_does_not_claim_success(self):
        def fake(argv, **kwargs):
            with open(kwargs["env"]["CDM_SNAPSHOT_PATH"], "w", encoding="utf-8") as stream:
                stream.write("{}")
            raise subprocess.TimeoutExpired(argv, 1)
        result = self.run_in_temp(fake)
        self.assertEqual(result["status"], "TIMEOUT")
        self.assertTrue(result["journal_persisted"])
        self.assertTrue(result["prechange_snapshot_persisted"])
        self.assertFalse(result["reboot_required"])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_final_journal_failure_preserves_configured_outcome(self):
        def fake(argv, **kwargs):
            with open(kwargs["env"]["CDM_SNAPSHOT_PATH"], "w", encoding="utf-8") as stream:
                stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
            return SimpleNamespace(returncode=0, stdout='{"Status":"CONFIGURED"}', stderr="")
        side_effect = [
            {"persisted": True, "record_id": "test", "journal_path": "prepared.json"},
            OSError("disk full"),
        ]
        patcher = patch(
            "cdrivemaster.migration.pagefile.persist_system_change_record",
            side_effect=side_effect,
        )
        result = self.run_in_temp(fake, patcher)
        self.assertEqual(result["status"], "CONFIGURED_REBOOT_REQUIRED")
        self.assertFalse(result["journal_persisted"])
        self.assertIn("disk full", result["journal_error"])


if __name__ == "__main__":
    unittest.main()
