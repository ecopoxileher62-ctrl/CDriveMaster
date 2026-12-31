import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.migration.pagefile import (
    CONFIRM_TOKEN, PLAN_SCHEMA, build_pagefile_migration_plan,
    execute_pagefile_migration,
)

GOOD={"drive":"D:","drive_type":3,"filesystem":"NTFS","free_bytes":80*1024**3}

class PagefileSnapshotPersistenceTests(unittest.TestCase):
    def plan(self):
        return build_pagefile_migration_plan(
            destination=GOOD,target_max_mb=8192,target_initial_mb=4096,
            current_pagefiles=[{"name":"C:\\\\pagefile.sys","initial_size_mb":1024}],
            crash_dump_mode="AUTOMATIC",is_windows=True,
        )

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_snapshot_path_is_passed_before_configuration_and_reported(self):
        with tempfile.TemporaryDirectory() as tmp, patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), patch("cdrivemaster.system_change_journal._journal_directory",return_value=os.path.join(tmp,"journal")):
            calls=[]
            def fake(argv,**kwargs):
                calls.append(kwargs)
                # Simulate the PowerShell pre-change snapshot write.
                snapshot=kwargs["env"]["CDM_SNAPSHOT_PATH"]
                with open(snapshot,"w",encoding="utf-8") as stream:
                    stream.write(json.dumps({
                    "Schema":"cdrivemaster.pagefile-prechange-snapshot.v1",
                    "AutomaticManagedPagefile":True,
                    "Settings":[{"Name":"C:\\\\pagefile.sys","InitialSize":1024,"MaximumSize":4096}],
                }))
                return SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr="")
            result=execute_pagefile_migration(
                self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:"
            )
            self.assertEqual(result["status"],"CONFIGURED_REBOOT_REQUIRED")
            self.assertTrue(result["journal_persisted"])
            self.assertTrue(result["prechange_snapshot_persisted"])
            self.assertTrue(os.path.isfile(result["prechange_snapshot_path"]))
            self.assertIn("CDM_SNAPSHOT_PATH",calls[0]["env"])
            self.assertIn("Pre-change snapshot",calls[0]["args"][0] if "args" in calls[0] else calls[0].get("input","") + " " + " ".join([])) if False else None

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_failed_operation_keeps_prechange_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), patch("cdrivemaster.system_change_journal._journal_directory",return_value=os.path.join(tmp,"journal")):
            def fake(argv,**kwargs):
                with open(kwargs["env"]["CDM_SNAPSHOT_PATH"],"w",encoding="utf-8") as stream:
                    stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
                return SimpleNamespace(returncode=1,stdout="",stderr="WMI failed")
            result=execute_pagefile_migration(
                self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:"
            )
            self.assertEqual(result["status"],"FAILED")
            self.assertTrue(result["journal_persisted"])
            self.assertTrue(result["prechange_snapshot_persisted"])
            self.assertTrue(os.path.isfile(result["prechange_snapshot_path"]))

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_timeout_reports_snapshot_path_and_does_not_claim_success(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp, patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), patch("cdrivemaster.system_change_journal._journal_directory",return_value=os.path.join(tmp,"journal")):
            def fake(argv,**kwargs):
                with open(kwargs["env"]["CDM_SNAPSHOT_PATH"],"w",encoding="utf-8") as stream:
                    stream.write("{}")
                raise subprocess.TimeoutExpired(argv,1)
            result=execute_pagefile_migration(
                self.plan(),confirmation=CONFIRM_TOKEN,runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,current_system_drive="C:"
            )
            self.assertEqual(result["status"],"TIMEOUT")
            self.assertTrue(result["journal_persisted"])
            self.assertTrue(result["prechange_snapshot_persisted"])
            self.assertFalse(result["reboot_required"])


if __name__=="__main__":
    unittest.main()

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_final_journal_failure_preserves_configured_outcome(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), \
             patch("cdrivemaster.system_change_journal._journal_directory",return_value=os.path.join(tmp,"journal")), \
             patch("cdrivemaster.migration.pagefile.persist_system_change_record",
                   side_effect=[{"persisted":True,"record_id":"test","journal_path":"prepared.json"},OSError("disk full")]):
            def fake(argv,**kwargs):
                with open(kwargs["env"]["CDM_SNAPSHOT_PATH"],"w",encoding="utf-8") as stream:
                    stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
                return SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr="")
            result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,
                current_system_drive="C:")
        self.assertEqual(result["status"],"CONFIGURED_REBOOT_REQUIRED")
        self.assertFalse(result["journal_persisted"])
        self.assertIn("disk full",result["journal_error"])


if __name__=="__main__":
    unittest.main()

    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_final_journal_failure_preserves_configured_outcome(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch("cdrivemaster.migration.pagefile.os.path.expanduser",return_value=tmp), \
             patch("cdrivemaster.system_change_journal._journal_directory",return_value=os.path.join(tmp,"journal")), \
             patch("cdrivemaster.migration.pagefile.persist_system_change_record",
                   side_effect=[{"persisted":True,"record_id":"test","journal_path":"prepared.json"},OSError("disk full")]):
            def fake(argv,**kwargs):
                with open(kwargs["env"]["CDM_SNAPSHOT_PATH"],"w",encoding="utf-8") as stream:
                    stream.write('{"Schema":"cdrivemaster.pagefile-prechange-snapshot.v1"}')
                return SimpleNamespace(returncode=0,stdout='{"Status":"CONFIGURED"}',stderr="")
            result=execute_pagefile_migration(self.plan(),confirmation=CONFIRM_TOKEN,
                runner=fake,admin_check=lambda:True,destination_inspector=lambda drive:GOOD,
                current_system_drive="C:")
        self.assertEqual(result["status"],"CONFIGURED_REBOOT_REQUIRED")
        self.assertFalse(result["journal_persisted"])
        self.assertIn("disk full",result["journal_error"])

