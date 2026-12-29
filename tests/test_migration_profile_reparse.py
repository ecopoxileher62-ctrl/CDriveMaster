import tempfile
import unittest
from pathlib import Path
from cdrivemaster.migration.profiles import _existing_dirs, discover_migration_profiles

class MigrationProfileReparseTests(unittest.TestCase):
    def test_leaf_symlink_is_not_followed_or_discovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            actual = root / "real-cache"
            actual.mkdir()
            link = root / "cache-link"
            try:
                link.symlink_to(actual, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable")
            rows = _existing_dirs([("test cache", link)], "regenerable_media_cache", "MEDIUM", "test")
            self.assertEqual(rows, [])

    def test_symlinked_parent_is_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            actual_parent = root / "real"
            actual_cache = actual_parent / "cache"
            actual_cache.mkdir(parents=True)
            link_parent = root / "redirect"
            try:
                link_parent.symlink_to(actual_parent, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable")
            candidate = link_parent / "cache"
            rows = _existing_dirs([("test cache", candidate)], "regenerable_media_cache", "MEDIUM", "test")
            self.assertEqual(rows, [])

    def test_regular_directory_remains_discoverable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "cache"
            cache.mkdir()
            rows = _existing_dirs([("test cache", cache)], "regenerable_media_cache", "MEDIUM", "test")
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]["discovery_path_reparse_checked"])

    def test_profile_discovery_schema_v2_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "Local"
            (local / "Adobe/Common/Media Cache Files").mkdir(parents=True)
            result = discover_migration_profiles(root, {"LOCALAPPDATA": str(local), "APPDATA": str(root / "Roaming")})
            self.assertEqual(result["schema"], "cdrivemaster.migration-profiles.v2")
            self.assertTrue(result["read_only"])
            self.assertFalse(result["automatic_migration_enabled"])
            self.assertEqual(result["candidate_count"], 1)

if __name__ == "__main__":
    unittest.main()
