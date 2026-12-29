import unittest
from unittest.mock import patch
from cdrivemaster.migration import windows_cache_cleanup as module


class WindowsCacheCleanupCoordinatorTests(unittest.TestCase):
    def test_non_windows_plan_is_blocked(self):
        if module.os.name == "nt":
            self.skipTest("Windows platform")
        with self.assertRaises(OSError):
            module.build_windows_cache_cleanup_plan({}, "D:\\CDM")

    def test_non_windows_execute_is_blocked(self):
        if module.os.name == "nt":
            self.skipTest("Windows platform")
        with self.assertRaises(OSError):
            module.execute_windows_cache_cleanup({}, confirm=True)

    def test_plan_wires_native_restart_manager(self):
        with patch.object(module, "_require_windows"), \
             patch.object(module, "build_cache_cleanup_plan", return_value={"ok": True}) as build:
            result = module.build_windows_cache_cleanup_plan({"path": "C:\\Cache"}, "D:\\CDM")
        self.assertEqual(result, {"ok": True})
        self.assertIs(build.call_args.kwargs["process_check"], module.check_directory_with_restart_manager)


if __name__ == "__main__":
    unittest.main()
