import tempfile
import unittest
from pathlib import Path

from cdrivemaster.migration.profiles import discover_migration_profiles
from cdrivemaster.migration.coordinator import activate_verified_migration


class MigrationProfileTests(unittest.TestCase):
    def test_discovers_only_cache_subfolders(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            local = home / "Local"
            cache = local / "Microsoft/Edge/User Data/Default/Cache"
            protected = local / "Microsoft/Edge/User Data/Default"
            cache.mkdir(parents=True)
            (protected / "Cookies").write_text("secret")
            result = discover_migration_profiles(
                home=home,
                env={"LOCALAPPDATA": str(local), "APPDATA": str(home / "Roaming")}
            )
            paths = [Path(x["path"]) for x in result["candidates"]]
            self.assertIn(cache.resolve(), paths)
            self.assertNotIn(protected.resolve(), paths)
            self.assertFalse(result["automatic_migration_enabled"])

    def test_developer_cache_requires_explicit_tool_config(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            cache = home / "pip-cache"
            cache.mkdir()
            result = discover_migration_profiles(
                home=home, env={"PIP_CACHE_DIR": str(cache)}
            )
            self.assertTrue(any(x["application"] == "pip cache" for x in result["candidates"]))

    def test_protected_categories_are_declared(self):
        result = discover_migration_profiles(home="/nonexistent", env={})
        self.assertIn("Docker volumes、容器可写层和镜像层", result["protected_categories"])
        self.assertFalse(result["execution_performed"])


class MigrationCoordinatorTests(unittest.TestCase):
    def test_confirmation_required(self):
        with self.assertRaises(PermissionError):
            activate_verified_migration({}, application_health_check=lambda a,b: {"healthy": True}, confirm=False)

    def test_application_health_callback_required(self):
        with self.assertRaises(RuntimeError):
            activate_verified_migration({}, application_health_check=None, confirm=True)


if __name__ == "__main__":
    unittest.main()
