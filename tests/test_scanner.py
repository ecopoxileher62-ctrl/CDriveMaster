import tempfile
import unittest
from pathlib import Path
from cdrivemaster.scanner import DriveScanner, classify_path

class ScannerTests(unittest.TestCase):
    def test_classify_temp(self):
        self.assertIn("临时文件", classify_path(Path(r"C:\Windows\Temp\a.tmp")))

    def test_scan_small_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "one.txt").write_text("hello", encoding="utf-8")
            sub = root / "sub"
            sub.mkdir()
            (sub / "two.bin").write_bytes(b"x" * 100)
            report = DriveScanner(str(root)).scan()
            self.assertEqual(report["totals"]["file_count"], 2)
            self.assertEqual(report["totals"]["logical_file_bytes"], 105)

if __name__ == "__main__":
    unittest.main()
