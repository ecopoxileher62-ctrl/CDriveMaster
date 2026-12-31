import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cdrivemaster import windows_paths


class WindowsPathHelperTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows-only path prefix")
    def test_extended_path_is_idempotent(self):
        first = windows_paths.extended_path("C:/Temp")
        second = windows_paths.extended_path(first)
        self.assertEqual(first, second)
        self.assertTrue(first.startswith(windows_paths.EXTENDED_PREFIX))

    def test_strip_extended_round_trip(self):
        plain = "C:\\Temp\\demo"
        self.assertEqual(windows_paths.strip_extended(windows_paths.extended_path(plain)), plain)
        self.assertEqual(windows_paths.strip_extended(plain), plain)

    def test_scandir_entries_returns_displayable_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.txt").write_text("a", encoding="utf-8")
            entries = windows_paths.scandir_entries(root)
            self.assertEqual(len(entries), 1)
            self.assertFalse(entries[0].path.startswith(windows_paths.EXTENDED_PREFIX))

    def test_stat_path_reads_file_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "payload.bin"
            target.write_bytes(b"0123456789")
            self.assertEqual(windows_paths.stat_path(target).st_size, 10)
            self.assertTrue(windows_paths.is_file(target))
            self.assertTrue(windows_paths.is_dir(target.parent))
            self.assertTrue(windows_paths.exists(target))

    def test_is_reparse_point_is_false_for_regular_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertFalse(windows_paths.is_reparse_point(Path(temp)))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_long_path_beyond_max_path_is_readable(self):
        base = Path(tempfile.gettempdir()) / ("cdm-long-path-" + os.urandom(4).hex())
        deep = base
        for index in range(14):
            deep = deep / f"segment{index:02d}_padding_padding_padding_padding"
        long_dir = deep / "leaf_padding_padding_padding_padding_padding_padding"
        long_file = long_dir / "payload.bin"
        try:
            windows_paths.ensure_directory(long_dir)
            with open(windows_paths.extended_path(long_file), "wb") as handle:
                handle.write(b"L" * 64)
            self.assertGreater(len(str(long_file)), 260)
            try:
                os.stat(str(long_file))
            except OSError:
                pass
            else:
                self.skipTest("Windows long-path policy permits unprefixed paths on this runner")
            self.assertEqual(windows_paths.stat_path(long_file).st_size, 64)
            entries = windows_paths.scandir_entries(long_dir)
            self.assertEqual(len(entries), 1)
            self.assertEqual(windows_paths.stat_path(entries[0].path).st_size, 64)
        finally:
            import shutil

            shutil.rmtree(windows_paths.extended_path(base), ignore_errors=True)


    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_duplicate_detection_works_below_max_path(self):
        from cdrivemaster.analysis.duplicates import find_exact_duplicates

        base = Path(tempfile.gettempdir()) / ("cdm-long-dup-" + os.urandom(4).hex())
        deep = base
        for index in range(14):
            deep = deep / f"segment{index:02d}_padding_padding_padding_padding"
        target = deep / "leaf_padding_padding_padding_padding_padding_padding"
        try:
            windows_paths.ensure_directory(target)
            payload = b"D" * (256 * 1024)
            for name in ("one.bin", "two.bin"):
                with open(windows_paths.extended_path(target / name), "wb") as handle:
                    handle.write(payload)
            report = find_exact_duplicates([str(target)], extensions=[".bin"], min_size_bytes=1024)
            self.assertEqual(len(report.get("duplicate_groups") or []), 1, report)
            self.assertEqual(report.get("hash_errors"), [])
        finally:
            import shutil

            shutil.rmtree(windows_paths.extended_path(base), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
