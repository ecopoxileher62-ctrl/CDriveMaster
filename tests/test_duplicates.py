import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.duplicates import find_exact_duplicates

class DuplicateFinderTests(unittest.TestCase):
    def test_detects_exact_duplicate_content(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            a=root/"a.zip"; b=root/"b.zip"
            payload=b"same-content"*1000
            a.write_bytes(payload); b.write_bytes(payload)
            report=find_exact_duplicates([root],min_size_bytes=1)
            self.assertEqual(report["duplicate_group_count"],1)
            group=report["duplicate_groups"][0]
            self.assertEqual(group["file_count"],2)
            self.assertEqual(group["theoretical_reclaim_upper_bytes"],len(payload))
            self.assertFalse(group["deletion_authorized"])

    def test_same_size_different_content_not_duplicate(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"a.iso").write_bytes(b"a"*100)
            (root/"b.iso").write_bytes(b"b"*100)
            report=find_exact_duplicates([root],min_size_bytes=1)
            self.assertEqual(report["duplicate_group_count"],0)

    def test_hardlink_alias_is_not_counted_as_extra_copy(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            a=root/"a.msi"; a.write_bytes(b"same"*100)
            b=root/"b.msi"
            try:
                b.hardlink_to(a)
            except OSError:
                self.skipTest("hard links unavailable")
            report=find_exact_duplicates([root],min_size_bytes=1)
            self.assertEqual(report["duplicate_group_count"],0)

    def test_extension_filter_and_min_size(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"a.tmp").write_bytes(b"x"*100)
            (root/"b.zip").write_bytes(b"x"*100)
            report=find_exact_duplicates([root],min_size_bytes=200)
            self.assertEqual(report["scanned_candidate_files"],0)

    def test_hash_budget_marks_truncated(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            data=b"same"*100
            (root/"a.zip").write_bytes(data)
            (root/"b.zip").write_bytes(data)
            report=find_exact_duplicates([root],min_size_bytes=1,max_total_hash_bytes=1)
            self.assertTrue(report["truncated"])
            self.assertEqual(report["duplicate_group_count"],0)

    def test_missing_root_rejected(self):
        with self.assertRaises((ValueError,FileNotFoundError)):
            find_exact_duplicates(["/definitely/not/a/real/folder"])

if __name__=="__main__": unittest.main()
