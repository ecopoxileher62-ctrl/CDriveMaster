import unittest, tempfile
from pathlib import Path
from cdrivemaster.migration.profiles import discover_migration_profiles
class G414CleanerIntegrationTests(unittest.TestCase):
    def test_known_cache_profiles_are_review_candidates_not_auto_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); local=root/"Local"; roaming=root/"Roaming"
            for p in ["Adobe/Common/Media Cache Files","Microsoft/Edge/User Data/Default/Cache","Google/Chrome/User Data/Profile 1/Code Cache"]:
                (local/p).mkdir(parents=True)
            (roaming/"Mozilla/Firefox/Profiles/abc/cache2").mkdir(parents=True)
            report=discover_migration_profiles(home=root,env={"LOCALAPPDATA":str(local),"APPDATA":str(roaming)})
            self.assertGreaterEqual(report["candidate_count"],4)
            for row in report["candidates"]:
                self.assertTrue(row["migration_candidate"])
                self.assertFalse(row["automatic_migration_enabled"])
    def test_user_profile_root_is_not_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); local=root/"Local"; roaming=root/"Roaming"
            (local/"Microsoft/Edge/User Data/Default").mkdir(parents=True)
            (local/"Microsoft/Edge/User Data/Default/Login Data").write_text("not a cache")
            report=discover_migration_profiles(home=root,env={"LOCALAPPDATA":str(local),"APPDATA":str(roaming)})
            self.assertEqual(report["candidate_count"],0)
    def test_cleaner_module_imports_without_opening_window(self):
        from cdrivemaster import cleaner_center
        self.assertTrue(callable(cleaner_center.open_cache_cleanup_center))
if __name__=="__main__":unittest.main()
