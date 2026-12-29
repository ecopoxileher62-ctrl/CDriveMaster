import tempfile
import unittest
from pathlib import Path

from cdrivemaster.scanner import DriveScanner


class ScannerTopFilesHeapTests(unittest.TestCase):
    def test_keeps_largest_100_files_in_descending_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(140):
                (root/f"file-{i:03}.bin").write_bytes(b"x" * (i + 1))
            result=DriveScanner(tmp).scan()
            rows=result["largest_files"]
            self.assertEqual(len(rows),100)
            sizes=[row["size_bytes"] for row in rows]
            self.assertEqual(sizes,sorted(sizes,reverse=True))
            self.assertEqual(sizes[0],140)
            self.assertEqual(sizes[-1],41)

    def test_equal_size_files_are_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(105):
                (root/f"same-{i:03}.bin").write_bytes(b"1234")
            rows=DriveScanner(tmp).scan()["largest_files"]
            self.assertEqual(len(rows),100)
            self.assertTrue(all(row["size_bytes"]==4 for row in rows))


if __name__=="__main__":
    unittest.main()
