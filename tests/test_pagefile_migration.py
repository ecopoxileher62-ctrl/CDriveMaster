import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.migration.pagefile import (
    CONFIRM_TOKEN, build_pagefile_migration_plan, execute_pagefile_migration,
    inspect_pagefile_destination,
)

GOOD = {"drive": "D:", "drive_type": 3, "filesystem": "NTFS", "free_bytes": 80 * 1024**3, "volume_serial_number": "A1B2C3D4"}


class PagefileMigrationTests(unittest.TestCase):
    def plan(self):
        return build_pagefile_migration_plan(
            destination=GOOD, target_max_mb=8192, target_initial_mb=4096,
            current_pagefiles=[{"name": "C:\\\\pagefile.sys"}],
            crash_dump_mode="AUTOMATIC", is_windows=True,
        )

    def test_plan_keeps_system_pagefile_for_dump_compatibility(self):
        plan = self.plan()
        self.assertEqual(plan["keep_system_drive_pagefile_mb"], 1024)
        self.assertTrue(plan["read_only"])
        self.assertTrue(plan["reboot_required"])

    def test_rejects_system_drive_as_destination(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(
                destination={**GOOD, "drive": "C:"}, target_max_mb=4096, is_windows=True
            )

    def test_rejects_network_or_removable_drive(self):
        for drive_type in (2, 4):
            with self.subTest(drive_type=drive_type), self.assertRaises(ValueError):
                build_pagefile_migration_plan(
                    destination={**GOOD, "drive_type": drive_type},
                    target_max_mb=4096, is_windows=True,
                )

    def test_rejects_non_ntfs(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(
                destination={**GOOD, "filesystem": "exFAT"},
                target_max_mb=4096, is_windows=True,
            )

    def test_rejects_insufficient_space(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(
                destination={**GOOD, "free_bytes": 2 * 1024**3},
                target_max_mb=8192, is_windows=True,
            )

    def test_requires_system_pagefile_for_automatic_dump(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(
                destination=GOOD, target_max_mb=4096,
                keep_system_drive_pagefile_mb=0,
                crash_dump_mode="AUTOMATIC", is_windows=True,
            )

    def test_rejects_invalid_size(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(
                destination=GOOD, target_max_mb=100, is_windows=True,
            )

    def test_destination_inspection_uses_fixed_drive_read_only_query(self):
        fake = lambda argv, **kw: SimpleNamespace(
            returncode=0,
            stdout='{"DeviceID":"D:","DriveType":3,"FileSystem":"NTFS","FreeSpace":1000,"Size":2000,"VolumeName":"Data","VolumeSerialNumber":"A1B2C3D4"}',
            stderr="",
        )
        result = inspect_pagefile_destination("D", runner=fake)
        self.assertEqual(result["drive_type"], 3)
        self.assertTrue(result["read_only"])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_execution_requires_confirmation_and_admin(self):
        plan = self.plan()
        with self.assertRaises(PermissionError):
            execute_pagefile_migration(
                plan, confirmation="yes", admin_check=lambda: True,
                destination_inspector=lambda drive: GOOD, current_system_drive="C:",
            )
        with self.assertRaises(PermissionError):
            execute_pagefile_migration(
                plan, confirmation=CONFIRM_TOKEN, admin_check=lambda: False,
                destination_inspector=lambda drive: GOOD, current_system_drive="C:",
            )

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_execution_reboot_and_no_shell(self):
        calls = []
        def fake(argv, **kwargs):
            calls.append((argv, kwargs))
            with open(kwargs["env"]["CDM_SNAPSHOT_PATH"], "w", encoding="utf-8") as stream:
                stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
            return SimpleNamespace(returncode=0, stdout='{"Status":"CONFIGURED"}', stderr="")
        with tempfile.TemporaryDirectory() as tmp, \
             patch("cdrivemaster.migration.pagefile.os.path.expanduser", return_value=tmp), \
             patch("cdrivemaster.system_change_journal._journal_directory", return_value=tmp + "/journal"):
            result = execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN, runner=fake,
                admin_check=lambda: True, destination_inspector=lambda drive: GOOD,
                current_system_drive="C:",
            )
        self.assertEqual(result["status"], "CONFIGURED_REBOOT_REQUIRED")
        self.assertTrue(result["reboot_required"])
        self.assertFalse(calls[0][1]["shell"])
        self.assertEqual(calls[0][1]["env"]["CDM_DEST_DRIVE"], "D:")

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_failed_execution_reports_rollback_attempt(self):
        def fake(argv, **kwargs):
            with open(kwargs["env"]["CDM_SNAPSHOT_PATH"], "w", encoding="utf-8") as stream:
                stream.write("{}")
            return SimpleNamespace(returncode=1, stdout="", stderr="WMI failed")
        with tempfile.TemporaryDirectory() as tmp, \
             patch("cdrivemaster.migration.pagefile.os.path.expanduser", return_value=tmp), \
             patch("cdrivemaster.system_change_journal._journal_directory", return_value=tmp + "/journal"):
            result = execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN, runner=fake,
                admin_check=lambda: True, destination_inspector=lambda drive: GOOD,
                current_system_drive="C:",
            )
        self.assertEqual(result["status"], "FAILED")
        self.assertTrue(result["rollback_attempted_on_error"])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_rechecks_target_capacity_before_wmi(self):
        calls = []
        with self.assertRaises(ValueError):
            execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN,
                runner=lambda *a, **k: calls.append(a), admin_check=lambda: True,
                destination_inspector=lambda drive: {**GOOD, "free_bytes": 1024},
                current_system_drive="C:",
            )
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_rejects_changed_destination_filesystem_before_wmi(self):
        calls = []
        with self.assertRaises(ValueError):
            execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN,
                runner=lambda *a, **k: calls.append(a), admin_check=lambda: True,
                destination_inspector=lambda drive: {**GOOD, "filesystem": "exFAT"},
                current_system_drive="C:",
            )
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_rejects_replaced_volume_with_same_drive_letter(self):
        calls = []
        with self.assertRaises(ValueError):
            execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN,
                runner=lambda *a, **k: calls.append(a), admin_check=lambda: True,
                destination_inspector=lambda drive: {**GOOD, "volume_serial_number": "FFFFFFFF"},
                current_system_drive="C:",
            )
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_prepared_journal_failure_blocks_wmi(self):
        calls = []
        with tempfile.TemporaryDirectory() as tmp, \
             patch("cdrivemaster.migration.pagefile.os.path.expanduser", return_value=tmp), \
             patch("cdrivemaster.migration.pagefile.persist_system_change_record", return_value={"persisted": False}):
            with self.assertRaises(OSError):
                execute_pagefile_migration(
                    self.plan(), confirmation=CONFIRM_TOKEN,
                    runner=lambda *a, **k: calls.append(a), admin_check=lambda: True,
                    destination_inspector=lambda drive: GOOD, current_system_drive="C:",
                )
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name", "nt")
    def test_rejects_plan_for_another_system_drive(self):
        calls = []
        with self.assertRaises(ValueError):
            execute_pagefile_migration(
                self.plan(), confirmation=CONFIRM_TOKEN,
                runner=lambda *a, **k: calls.append(a), admin_check=lambda: True,
                destination_inspector=lambda drive: GOOD, current_system_drive="E:",
            )
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
