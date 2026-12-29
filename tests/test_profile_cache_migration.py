import tempfile, unittest
from pathlib import Path
from cdrivemaster.migration.profile_cache import (
    list_migratable_cache_profiles, build_profile_cache_migration_review
)

class ProfileCacheMigrationTests(unittest.TestCase):
    def test_inventory_only_lists_known_cache_leaf(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp); local=home/"Local"
            cache=local/"Microsoft/Edge/User Data/Default/Cache"; cache.mkdir(parents=True)
            profile=local/"Microsoft/Edge/User Data/Default"; (profile/"Cookies").write_text("private")
            report=list_migratable_cache_profiles(
                home=home, env={"LOCALAPPDATA":str(local),"APPDATA":str(home/"Roaming")}
            )
            paths=[Path(x["path"]) for x in report["candidates"]]
            self.assertIn(cache.resolve(),paths)
            self.assertNotIn(profile.resolve(),paths)
            self.assertTrue(all(x["execution_enabled"] is False for x in report["candidates"]))
    def test_rejects_non_cache_category(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"Cache"; path.mkdir()
            profile={"category":"browser_profile","path":str(path),
                     "automatic_migration_enabled":False,"execution_enabled":False}
            with self.assertRaises(ValueError):
                build_profile_cache_migration_review(profile,tmp)
    def test_rejects_profile_root_even_if_category_claims_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Default"; root.mkdir()
            profile={"category":"browser_rebuildable_cache","path":str(root),
                     "automatic_migration_enabled":False,"execution_enabled":False}
            with self.assertRaises(ValueError):
                build_profile_cache_migration_review(profile,tmp)
    def test_rejects_enabled_execution_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Cache"; root.mkdir()
            profile={"category":"browser_rebuildable_cache","path":str(root),
                     "automatic_migration_enabled":False,"execution_enabled":True}
            with self.assertRaises(ValueError):
                build_profile_cache_migration_review(profile,tmp)
    def test_cross_volume_preflight_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); cache=root/"Cache"; cache.mkdir()
            (cache/"a.bin").write_bytes(b"cache-data")
            target=root/"target"; target.mkdir()
            profile={"application":"Test Browser Cache","category":"browser_rebuildable_cache",
                     "path":str(cache),"automatic_migration_enabled":False,"execution_enabled":False}
            # Fake volume identity only in this unit test; real GUI path uses OS volume IDs.
            from unittest.mock import patch
            fake_plan = {
                "schema":"cdrivemaster.migration-plan.v1",
                "source":str(cache.resolve()), "target_parent":str(target.resolve()),
                "target_name":"Cache.CDM-Migrated-test", "file_count":1,
                "total_bytes":9, "target_free_bytes":10**9, "required_free_bytes":9,
                "capacity_ok":True, "different_volume":True, "manifest":[
                    {"relative_path":"a.bin","size_bytes":9,"mtime_ns":1,"mode":0o644}
                ], "rejected":[], "copy_enabled":False, "link_enabled":False,
                "source_delete_enabled":False
            }
            with patch("cdrivemaster.migration.profile_cache.build_migration_plan", return_value=fake_plan) as mocked:
                review=build_profile_cache_migration_review(profile,target,min_free_margin_bytes=0)
            self.assertTrue(mocked.call_args.kwargs["require_different_volume"])
            self.assertEqual(review["file_count"],1)
            self.assertFalse(review["copy_enabled"])
            self.assertFalse(review["source_delete_enabled"])
            self.assertTrue(review["application_health_required"])
            self.assertFalse((target/"Cache").exists())
    def test_rejects_symlink_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); real=root/"Cache"; real.mkdir(); link=root/"Alias"; 
            try: link.symlink_to(real,target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            profile={"category":"browser_rebuildable_cache","path":str(link),
                     "automatic_migration_enabled":False,"execution_enabled":False}
            with self.assertRaises(ValueError):
                build_profile_cache_migration_review(profile,root)

if __name__=="__main__": unittest.main()
