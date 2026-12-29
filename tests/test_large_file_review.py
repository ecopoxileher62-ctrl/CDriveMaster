import unittest
from datetime import datetime, timezone
from cdrivemaster.analysis.large_file_review import classify_large_file, build_large_file_review

class LargeFileReviewTests(unittest.TestCase):
    def test_windows_and_program_files_are_protected(self):
        row = classify_large_file({"path": r"C:\Windows\Installer\patch.msi", "size_bytes": 5_000_000_000})
        self.assertEqual(row["risk"], "极高")
        self.assertFalse(row["deletion_authorized"])

    def test_virtual_disk_and_database_are_highest_risk(self):
        for path in [r"C:\VMs\lab.vhdx", r"C:\Users\A\mail.pst", r"C:\data\app.sqlite"]:
            row = classify_large_file({"path": path, "size_bytes": 1})
            self.assertEqual(row["risk"], "极高")

    def test_personal_downloads_are_protected(self):
        row = classify_large_file({"path": r"C:\Users\A\Downloads\archive.zip", "size_bytes": 2})
        self.assertEqual(row["group"], "个人文件")
        self.assertEqual(row["risk"], "高")

    def test_package_is_review_only_not_junk(self):
        row = classify_large_file({"path": r"C:\Temp\old-installer.exe", "size_bytes": 123})
        self.assertEqual(row["group"], "安装包/压缩归档")
        self.assertFalse(row["migration_authorized"])
        self.assertIn("唯一副本", row["action"])

    def test_modified_age_is_calculated_without_using_age_as_delete_rule(self):
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        row = classify_large_file({
            "path": r"C:\Temp\large.zip", "size_bytes": 123,
            "modified_at": "2026-12-01T00:00:00+00:00"
        }, now=now)
        self.assertEqual(row["age_days"], 21)
        self.assertFalse(row["deletion_authorized"])

    def test_report_groups_and_caps(self):
        report = build_large_file_review({"largest_files": [
            {"path": r"C:\Users\A\Videos\a.mp4", "size_bytes": 10},
            {"path": r"C:\Program Files\App\b.dll", "size_bytes": 20},
        ]}, limit=1)
        self.assertEqual(report["file_count"], 1)
        self.assertIn("groups", report)
        self.assertFalse(report["execution_performed"])

if __name__ == "__main__":
    unittest.main()
