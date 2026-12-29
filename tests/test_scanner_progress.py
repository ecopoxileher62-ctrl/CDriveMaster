import unittest
from cdrivemaster.scanner import DriveScanner


class ScannerProgressTests(unittest.TestCase):
    def test_progress_callback_reports_counts_and_completion(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"sub").mkdir()
            (root/"a.txt").write_text("hello",encoding="utf-8")
            (root/"sub"/"b.txt").write_text("world",encoding="utf-8")
            updates=[]
            result=DriveScanner(str(root)).scan(progress_callback=updates.append)
            self.assertTrue(updates)
            self.assertTrue(updates[-1]["complete"])
            self.assertEqual(updates[-1]["file_count"],2)
            self.assertEqual(result["totals"]["file_count"],2)

    def test_callback_exception_does_not_abort_scan(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"a.txt").write_text("hello",encoding="utf-8")
            def broken(_):
                raise RuntimeError("observer failed")
            result=DriveScanner(tmp).scan(progress_callback=broken)
            self.assertEqual(result["totals"]["file_count"],1)


if __name__=="__main__":
    unittest.main()
