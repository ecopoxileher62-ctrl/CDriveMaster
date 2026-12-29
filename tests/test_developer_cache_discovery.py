import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cdrivemaster.analysis.developer_cache import build_developer_cache_report


class DeveloperCacheDiscoveryTests(unittest.TestCase):
    def test_queries_tool_for_its_default_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"npm-cache";cache.mkdir()
            (cache/"item").write_bytes(b"12345")
            calls=[]
            def which(name): return f"/tools/{name}"
            def runner(argv, **kwargs):
                calls.append((argv,kwargs))
                return SimpleNamespace(returncode=0,stdout=str(cache)+"\n",stderr="")
            report=build_developer_cache_report(
                env={},discover_defaults=True,which=which,runner=runner)
            npm=next(x for x in report["package_managers"] if x["tool"]=="npm")
            self.assertEqual(Path(npm["path"]),cache.resolve())
            self.assertEqual(npm["measurement"]["logical_bytes"],5)
            self.assertEqual(npm["discovery_state"],"DISCOVERED")
            self.assertEqual(len(calls),4)
            self.assertTrue(all(x[1]["shell"] is False for x in calls))

    def test_environment_override_takes_precedence_without_cli_query(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"configured";cache.mkdir()
            def runner(*a,**k): raise AssertionError("configured path must not query CLI")
            report=build_developer_cache_report(
                env={"NPM_CONFIG_CACHE":str(cache)},discover_defaults=True,
                which=lambda n: None,runner=runner)
            npm=next(x for x in report["package_managers"] if x["tool"]=="npm")
            self.assertEqual(Path(npm["path"]),cache.resolve())
            self.assertEqual(npm["discovery_state"],"ENV_CONFIGURED")

    def test_missing_tool_is_reported_without_guessing(self):
        report=build_developer_cache_report(env={},discover_defaults=True,which=lambda n:None)
        for row in report["package_managers"]:
            self.assertIsNone(row["path"])
            self.assertEqual(row["discovery_state"],"TOOL_NOT_INSTALLED")

    def test_non_absolute_tool_output_is_rejected(self):
        report=build_developer_cache_report(env={},discover_defaults=True,
            which=lambda n:"tool.exe",
            runner=lambda *a,**k:SimpleNamespace(returncode=0,stdout="relative/cache",stderr=""))
        npm=next(x for x in report["package_managers"] if x["tool"]=="npm")
        self.assertIsNone(npm["path"])
        self.assertEqual(npm["discovery_state"],"INVALID_NON_ABSOLUTE_PATH")

    def test_failed_query_does_not_fallback_to_guessed_path(self):
        report=build_developer_cache_report(env={},discover_defaults=True,
            which=lambda n:"tool.exe",
            runner=lambda *a,**k:SimpleNamespace(returncode=1,stdout="",stderr="not configured"))
        npm=next(x for x in report["package_managers"] if x["tool"]=="npm")
        self.assertIsNone(npm["path"])
        self.assertEqual(npm["discovery_state"],"QUERY_FAILED")


if __name__=="__main__": unittest.main()
