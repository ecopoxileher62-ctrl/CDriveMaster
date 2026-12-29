import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.inventory import analyze_directories

class DirectoryInventoryNestedRootsTests(unittest.TestCase):
    def test_nested_roots_each_report_their_own_full_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            child = root / "child"
            child.mkdir()
            (root / "top.bin").write_bytes(b"1234")
            (child / "inside.bin").write_bytes(b"123456")
            report = analyze_directories([
                (root, "parent", "高", "只读"),
                (child, "child", "中", "只读"),
            ])
            by_name = {row["category"]: row for row in report["findings"]}
            self.assertEqual(by_name["parent"]["bytes"], 10)
            self.assertEqual(by_name["child"]["bytes"], 6)
            self.assertTrue(report["totals_are_non_additive"])

    def test_overlapping_roots_are_explicitly_non_additive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"abc")
            report = analyze_directories([
                (root, "all", "高", "只读"),
                (root, "same", "高", "只读"),
            ])
            self.assertTrue(report["totals_are_non_additive"])
            self.assertEqual(len(report["findings"]), 2)
            self.assertEqual(report["findings"][0]["bytes"], 3)
            self.assertEqual(report["findings"][1]["bytes"], 3)

    def test_reparse_point_directory_is_not_traversed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real"
            real.mkdir()
            (real / "secret.bin").write_bytes(b"secret")
            link = root / "link"
            try:
                link.symlink_to(real, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlink unavailable")
            report = analyze_directories([(root, "root", "高", "只读")])
            self.assertEqual(report["findings"][0]["bytes"], 6)

if __name__ == "__main__":
    unittest.main()
