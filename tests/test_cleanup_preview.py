import tempfile
import time
import unittest
from pathlib import Path
from cdrivemaster.cleaning.preview import preview_cleanup_candidates

class CleanupPreviewTests(unittest.TestCase):
    def test_old_file_is_candidate_but_not_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "old.tmp"
            f.write_bytes(b"x" * 123)
            old = time.time() - 20 * 86400
            import os
            os.utime(f, (old, old))
            report = preview_cleanup_candidates([(root, "TEST-001", "测试临时文件", "低", 7)])
            self.assertEqual(report["candidate_count"], 1)
            self.assertEqual(report["candidate_bytes"], 123)
            self.assertTrue(f.exists())
            self.assertFalse(report["deletion_performed"])
            self.assertEqual(report["rules"]["TEST-001"]["files"], 1)

    def test_recent_file_not_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "new.tmp").write_text("new")
            report = preview_cleanup_candidates([(root, "TEST-002", "测试", "低", 7)])
            self.assertEqual(report["candidate_count"], 0)

    def test_nested_files_and_directory_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sub = root / "nested"
            sub.mkdir()
            f1 = sub / "a.cache"
            f2 = sub / "b.cache"
            f1.write_bytes(b"a" * 10)
            f2.write_bytes(b"b" * 20)
            old = time.time() - 10 * 86400
            import os
            os.utime(f1, (old, old))
            os.utime(f2, (old, old))
            report = preview_cleanup_candidates([(root, "TEST-003", "缓存", "中", 5)])
            self.assertEqual(report["candidate_count"], 2)
            self.assertEqual(report["candidate_bytes"], 30)
            self.assertEqual(report["categories"]["缓存"]["files"], 2)

if __name__ == "__main__":
    unittest.main()
