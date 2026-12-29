import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.inventory import analyze_directories

class InventoryTests(unittest.TestCase):
    def test_inventory_counts_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "one.bin").write_bytes(b"x" * 13)
            sub = root / "sub"
            sub.mkdir()
            (sub / "two.bin").write_bytes(b"y" * 17)
            report = analyze_directories([(root, "测试目录", "高", "只分析")])
            self.assertEqual(report["findings"][0]["bytes"], 30)
            self.assertEqual(report["findings"][0]["files"], 2)
            self.assertTrue(report["read_only"])
            self.assertEqual(report["files_opened_or_read"], 0)

    def test_scan_limit_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(10):
                (root / f"{i}.dat").write_bytes(b"x")
            report = analyze_directories([(root, "测试", "高", "只分析")], max_items=3)
            self.assertTrue(report["truncated"])

if __name__ == "__main__":
    unittest.main()
