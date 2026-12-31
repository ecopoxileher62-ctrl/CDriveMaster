import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.migration.pagefile import (
    CONFIRM_TOKEN, build_pagefile_migration_plan, execute_pagefile_migration,
    inspect_pagefile_destination,
)
GOOD={"drive":"D:","drive_type":3,"filesystem":"NTFS","free_bytes":80*1024**3}
class PagefileMigrationTests(unittest.TestCase):
    def plan(self):
        return build_pagefile_migration_plan(destination=GOOD,target_max_mb=8192,
            target_initial_mb=4096,current_pagefiles=[{"name":"C:\\\\pagefile.sys"}],
            crash_dump_mode="AUTOMATIC",is_windows=True)
    def test_plan_keeps_system_pagefile_for_dump_compatibility(self):
        p=self.plan(); self.assertEqual(p["keep_system_drive_pagefile_mb"],1024)
        self.assertTrue(p["read_only"]); self.assertTrue(p["reboot_required"])
    def test_rejects_system_drive_as_destination(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(destination={**GOOD,"drive":"C:"},target_max_mb=4096,is_windows=True)
    def test_rejects_network_or_removable_drive(self):
        for typ in (2,4):
            with self.assertRaises(ValueError):
                build_pagefile_migration_plan(destination={**GOOD,"drive_type":typ},target_max_mb=4096,is_windows=True)
    def test_rejects_non_ntfs(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(destination={**GOOD,"filesystem":"exFAT"},target_max_mb=4096,is_windows=True)
    def test_rejects_insufficient_space(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(destination={**GOOD,"free_bytes":2*1024**3},target_max_mb=8192,is_windows=True)
    def test_requires_system_pagefile_for_automatic_dump(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(destination=GOOD,target_max_mb=4096,keep_system_drive_pagefile_mb=0,crash_dump_mode="AUTOMATIC",is_windows=True)
    def test_rejects_invalid_size(self):
        with self.assertRaises(ValueError):
            build_pagefile_migration_plan(destination=GOOD,target_max_mb=100,is_windows=True)
    def test_destination_inspection_uses_fixed_drive_read_only_query(self):
        fake=lambda argv,**kw:SimpleNamespace(returncode=0,stdout='{"DeviceID":"D:","DriveType":3,"FileSystem":"NTFS","FreeSpace":1000,"Size":2000,"VolumeName":"Data"}',stderr="")
        result=inspect_pagefile_destination("D",runner=fake)
        self.assertEqual(result["drive_type"],3); self.assertTrue(result["read_only"])
    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_execution_requires_confirmation_and_admin(self):
        p=self.plan()
        with self.assertRaises(PermissionError): execute_pagefile_migration(p,confirmation="yes",admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:")
        with self.assertRaises(PermissionError): execute_pagefile_migration(p,confirmation=CONFIRM_TOKEN,admin_check=lambda:False,destination_inspector=lambda drive:GOOD,current_system_drive="C:")
    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_execution_reboot_and_no_shell(self):
        calls=[]
        def fake(argv,**kw):
            calls.append((argv,kw)); return SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr="")
        result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:")
        self.assertEqual(result["status"],"CONFIGURED_REBOOT_REQUIRED")
        self.assertTrue(result["reboot_required"]); self.assertFalse(calls[0][1]["shell"])
        self.assertEqual(calls[0][1]["env"]["CDM_DEST_DRIVE"],"D:")
    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_failed_execution_reports_rollback_attempt(self):
        fake=lambda argv,**kw:SimpleNamespace(returncode=1,stdout="",stderr="WMI failed")
        result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:")
        self.assertEqual(result["status"],"FAILED"); self.assertTrue(result["rollback_attempted_on_error"])
if __name__=="__main__": unittest.main()

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rechecks_target_volume_and_capacity_before_wmi(self):
        calls=[]
        fake=lambda argv,**kw:(calls.append(argv) or SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr=""))
        result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,
            admin_check=lambda:True,destination_inspector=lambda drive:{**GOOD,"free_bytes":1024},current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rejects_changed_destination_filesystem_before_wmi(self):
        calls=[]
        with self.assertRaises(ValueError):
            execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                destination_inspector=lambda drive:{**GOOD,"filesystem":"exFAT"},current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_prepared_journal_failure_blocks_wmi(self):
        calls=[]
        with patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), \
             patch("cdrivemaster.migration.pagefile.persist_system_change_record",return_value={"persisted":False}):
            with self.assertRaises(OSError):
                execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                    runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                    destination_inspector=lambda drive:GOOD,current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rejects_plan_for_another_system_drive(self):
        calls=[]
        with self.assertRaises(ValueError):
            execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                destination_inspector=lambda drive:GOOD,current_system_drive="E:")
        self.assertEqual(calls, [])


if __name__=="__main__": unittest.main()

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rechecks_target_volume_and_capacity_before_wmi(self):
        calls=[]
        fake=lambda argv,**kw:(calls.append(argv) or SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr=""))
        result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,
            admin_check=lambda:True,destination_inspector=lambda drive:{**GOOD,"free_bytes":1024},current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rejects_changed_destination_filesystem_before_wmi(self):
        calls=[]
        with self.assertRaises(ValueError):
            execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                destination_inspector=lambda drive:{**GOOD,"filesystem":"exFAT"},current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_prepared_journal_failure_blocks_wmi(self):
        calls=[]
        with patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), \
             patch("cdrivemaster.migration.pagefile.persist_system_change_record",return_value={"persisted":False}):
            with self.assertRaises(OSError):
                execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                    runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                    destination_inspector=lambda drive:GOOD,current_system_drive="C:")
        self.assertEqual(calls, [])

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_rejects_plan_for_another_system_drive(self):
        calls=[]
        with self.assertRaises(ValueError):
            execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=lambda *a,**k:calls.append(a),admin_check=lambda:True,
                destination_inspector=lambda drive:GOOD,current_system_drive="E:")
        self.assertEqual(calls, [])

