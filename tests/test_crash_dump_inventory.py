import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.crash_dumps import build_crash_dump_report, DEFAULT_RELATIVE_TARGETS


class CrashDumpInventoryTests(unittest.TestCase):
    def test_inventory_counts_known_dump_targets_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"MEMORY.DMP").write_bytes(b"x"*100)
            mini=root/"Minidump";mini.mkdir()
            (mini/"a.dmp").write_bytes(b"y"*50)
            unknown=root/"unrelated.bin";unknown.write_bytes(b"z"*999)
            report=build_crash_dump_report(root)
        self.assertEqual(report["total_file_count"],2)
        self.assertEqual(report["total_logical_bytes"],150)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["cleanup_enabled"])
        self.assertEqual(len(report["targets"]),len(DEFAULT_RELATIVE_TARGETS))

    def test_missing_targets_are_reported_without_guessing(self):
        with tempfile.TemporaryDirectory() as tmp:
            report=build_crash_dump_report(tmp)
        self.assertTrue(all(x["status"]=="NOT_FOUND" for x in report["targets"]))
        self.assertEqual(report["total_logical_bytes"],0)

    def test_symlink_target_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); actual=root/"actual";actual.mkdir()
            link=root/"Minidump"
            try: link.symlink_to(actual,target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            report=build_crash_dump_report(root)
        row=next(x for x in report["targets"] if x["category"]=="SYSTEM_MINIDUMP")
        self.assertEqual(row["status"],"REPARSE_POINT_BLOCKED")
        self.assertEqual(row["logical_bytes"],0)

    def test_reparse_child_is_not_followed_and_scan_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"Minidump";folder.mkdir()
            target=root/"outside";target.mkdir()
            (target/"secret.dmp").write_bytes(b"q"*200)
            link=folder/"linked"
            try: link.symlink_to(target,target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            report=build_crash_dump_report(root)
        row=next(x for x in report["targets"] if x["category"]=="SYSTEM_MINIDUMP")
        self.assertEqual(row["status"],"INCOMPLETE")
        self.assertEqual(row["logical_bytes"],0)
        self.assertGreater(row["errors"],0)

    def test_scan_limit_marks_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); folder=root/"Minidump";folder.mkdir()
            for i in range(5): (folder/f"{i}.dmp").write_bytes(b"x")
            report=build_crash_dump_report(root,max_entries_per_target=2)
        row=next(x for x in report["targets"] if x["category"]=="SYSTEM_MINIDUMP")
        self.assertTrue(row["truncated"])
        self.assertEqual(row["status"],"INCOMPLETE")

if __name__=="__main__":unittest.main()
