import unittest
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.migration.pagefile import (
    PLAN_SCHEMA, evaluate_pagefile_migration_state,
    verify_pagefile_migration_after_reboot,
)

PLAN={
 "schema":PLAN_SCHEMA,"destination_drive":"D:","system_drive":"C:",
 "target_initial_mb":4096,"target_max_mb":8192,
 "keep_system_drive_pagefile_mb":1024,
}
SETTINGS=[
 {"name":"D:\\pagefile.sys","initial_size_mb":4096,"maximum_size_mb":8192},
 {"name":"C:\\pagefile.sys","initial_size_mb":1024,"maximum_size_mb":1024},
]
USAGE=[
 {"name":"D:\\pagefile.sys","allocated_base_size_mb":8192,"current_usage_mb":300,"peak_usage_mb":600},
 {"name":"C:\\pagefile.sys","allocated_base_size_mb":1024,"current_usage_mb":100,"peak_usage_mb":200},
]
class PagefilePostRebootVerificationTests(unittest.TestCase):
    def test_matching_live_state_verifies(self):
        result=evaluate_pagefile_migration_state(PLAN,automatic_managed=False,
                                                settings=SETTINGS,usage=USAGE)
        self.assertEqual(result["status"],"VERIFIED")
        self.assertTrue(result["verified"])
        self.assertFalse(result["changes_made"])
    def test_missing_active_destination_is_mismatch(self):
        result=evaluate_pagefile_migration_state(PLAN,automatic_managed=False,
                                                settings=SETTINGS,usage=USAGE[1:])
        self.assertEqual(result["status"],"MISMATCH")
        self.assertFalse(result["checks"]["destination_pagefile_active"])
    def test_wrong_automatic_management_or_size_is_mismatch(self):
        wrong=[{**SETTINGS[0],"maximum_size_mb":4096},SETTINGS[1]]
        result=evaluate_pagefile_migration_state(PLAN,automatic_managed=True,
                                                settings=wrong,usage=USAGE)
        self.assertEqual(result["status"],"MISMATCH")
        self.assertFalse(result["checks"]["automatic_management_disabled"])
        self.assertFalse(result["checks"]["destination_size_matches"])
    def test_missing_system_pagefile_is_mismatch_when_plan_retains_it(self):
        result=evaluate_pagefile_migration_state(PLAN,automatic_managed=False,
                                                settings=SETTINGS[:1],usage=USAGE[:1])
        self.assertFalse(result["checks"]["system_pagefile_retained"])
    def test_case_and_slash_insensitive_paths(self):
        settings=[{**SETTINGS[0],"name":"d:/PAGEFILE.SYS"},
                  {**SETTINGS[1],"name":"c:/PageFile.sys"}]
        usage=[{**USAGE[0],"name":"D:/PAGEFILE.SYS"},
               {**USAGE[1],"name":"C:/PAGEFILE.SYS"}]
        result=evaluate_pagefile_migration_state(PLAN,automatic_managed=False,
                                                settings=settings,usage=usage)
        self.assertTrue(result["verified"])
    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_live_query_parses_wmi_and_is_read_only(self):
        payload='{"AutomaticManagedPagefile":false,"Settings":[{"Name":"D:\\\\pagefile.sys","InitialSize":4096,"MaximumSize":8192},{"Name":"C:\\\\pagefile.sys","InitialSize":1024,"MaximumSize":1024}],"Usage":[{"Name":"D:\\\\pagefile.sys","AllocatedBaseSize":8192,"CurrentUsage":10,"PeakUsage":20},{"Name":"C:\\\\pagefile.sys","AllocatedBaseSize":1024,"CurrentUsage":1,"PeakUsage":2}]}'
        fake=lambda *a,**k:SimpleNamespace(returncode=0,stdout=payload,stderr="")
        result=verify_pagefile_migration_after_reboot(PLAN,runner=fake)
        self.assertEqual(result["status"],"VERIFIED")
        self.assertTrue(result["read_only"])
        self.assertFalse(result["changes_made"])
    @patch("cdrivemaster.migration.pagefile.os.name","nt")
    def test_query_failure_not_verified(self):
        fake=lambda *a,**k:SimpleNamespace(returncode=5,stdout="",stderr="access denied")
        result=verify_pagefile_migration_after_reboot(PLAN,runner=fake)
        self.assertEqual(result["status"],"QUERY_FAILED")
        self.assertFalse(result["verified"])
if __name__=="__main__": unittest.main()
