import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cdrivemaster.migration.application_adapters import (
    run_chromium_isolated_cache_smoke, CACHE_PROBE_MARKER, ADAPTER_ID
)


class ChromiumCacheIOSmokeTests(unittest.TestCase):
    def setup_case(self, root):
        source = root / "source"
        target = root / "target"
        exe = root / "chrome.exe"
        source.mkdir()
        target.mkdir()
        exe.write_bytes(b"test executable placeholder")
        return source, target, exe, {
            "status": "STAGED_AND_VERIFIED",
            "source": str(source),
            "staging_directory": str(target),
        }

    def test_requires_verified_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, _ = self.setup_case(root)
            with self.assertRaises(ValueError):
                run_chromium_isolated_cache_smoke(
                    {"status": "FAILED", "source": str(source), "staging_directory": str(target)},
                    str(exe), platform_is_windows=True
                )

    def test_rejects_non_chromium_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, staging = self.setup_case(root)
            other = root / "firefox.exe"
            other.write_bytes(b"x")
            with self.assertRaises(ValueError):
                run_chromium_isolated_cache_smoke(staging, str(other), platform_is_windows=True)

    def test_rejects_non_windows_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, staging = self.setup_case(root)
            with self.assertRaises(OSError):
                run_chromium_isolated_cache_smoke(staging, str(exe), platform_is_windows=False)

    def test_local_fixture_and_cache_write_report_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, staging = self.setup_case(root)

            def fake_runner(args, **kwargs):
                if "--version" in args:
                    return SimpleNamespace(returncode=0, stdout="Google Chrome 131.0", stderr="")
                cache_arg = next(x.split("=", 1)[1] for x in args if x.startswith("--disk-cache-dir="))
                probe = Path(cache_arg)
                (probe / "data_0").write_bytes(b"cache" * 100)
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"<html>{CACHE_PROBE_MARKER}</html>",
                    stderr=""
                )

            report = run_chromium_isolated_cache_smoke(
                staging, str(exe), runner=fake_runner, platform_is_windows=True
            )
            self.assertEqual(report["status"], "PARTIAL")
            self.assertEqual(report["adapter_id"], ADAPTER_ID)
            self.assertFalse(report["real_profile_tested"])
            self.assertFalse(report["network_accessed"])
            self.assertTrue(report["staging_probe_removed"])
            self.assertTrue(any(x["name"] == "chromium_disk_cache_write" and x["status"] == "PASS"
                                for x in report["checks"]))
            self.assertEqual(list(target.iterdir()), [])

    def test_cache_write_absence_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, staging = self.setup_case(root)

            def fake_runner(args, **kwargs):
                if "--version" in args:
                    return SimpleNamespace(returncode=0, stdout="Microsoft Edge 131", stderr="")
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"<html>{CACHE_PROBE_MARKER}</html>",
                    stderr=""
                )

            with self.assertRaises(RuntimeError):
                run_chromium_isolated_cache_smoke(
                    staging, str(exe), runner=fake_runner, platform_is_windows=True
                )
            self.assertEqual(list(target.iterdir()), [])

    def test_probe_is_confined_to_staging_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target, exe, staging = self.setup_case(root)
            observed = {}

            def fake_runner(args, **kwargs):
                if "--version" in args:
                    return SimpleNamespace(returncode=0, stdout="Microsoft Edge 131", stderr="")
                cache_arg = next(x.split("=", 1)[1] for x in args if x.startswith("--disk-cache-dir="))
                observed["cache"] = Path(cache_arg)
                (observed["cache"] / "index").write_bytes(b"abc")
                return SimpleNamespace(returncode=0, stdout=CACHE_PROBE_MARKER, stderr="")

            run_chromium_isolated_cache_smoke(
                staging, str(exe), runner=fake_runner, platform_is_windows=True
            )
            self.assertEqual(observed["cache"].parent, target)
            self.assertFalse(observed["cache"].exists())


if __name__ == "__main__":
    unittest.main()
