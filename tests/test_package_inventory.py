import tempfile
import unittest
from pathlib import Path
from cdrivemaster.analysis.package_inventory import build_package_inventory, discover_package_roots


class PackageInventoryTests(unittest.TestCase):
    def test_finds_installers_and_archives_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Downloads";root.mkdir()
            (root/"setup.exe").write_bytes(b"x"*100)
            (root/"driver.zip").write_bytes(b"y"*200)
            (root/"notes.txt").write_text("not a package")
            result=build_package_inventory([{"label":"Downloads","path":str(root)}])
        self.assertEqual(result["package_count"],2)
        self.assertEqual(result["logical_bytes"],300)
        self.assertFalse(result["deletion_enabled"])
        self.assertTrue(all(not x["safe_to_delete"] for x in result["packages"]))

    def test_minimum_size_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"small.msi").write_bytes(b"x")
            (root/"large.msi").write_bytes(b"x"*20)
            result=build_package_inventory([{"path":str(root)}],min_size_bytes=10)
        self.assertEqual(result["package_count"],1)
        self.assertEqual(result["packages"][0]["name"],"large.msi")

    def test_missing_root_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=build_package_inventory([{"path":str(Path(tmp)/"missing")}])
        self.assertEqual(result["package_count"],0)
        self.assertEqual(result["roots"][0]["status"],"NOT_FOUND")

    def test_reparse_root_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp); actual=base/"actual";actual.mkdir()
            link=base/"link"
            try: link.symlink_to(actual,target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            result=build_package_inventory([{"path":str(link)}])
        self.assertEqual(result["roots"][0]["status"],"BLOCKED")
        self.assertEqual(result["package_count"],0)

    def test_scan_limit_marks_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i in range(5): (root/f"{i}.exe").write_bytes(b"x")
            result=build_package_inventory([{"path":str(root)}],max_entries=2)
        self.assertTrue(result["truncated"])
        self.assertFalse(result["deletion_enabled"])

    def test_invalid_scan_limit_rejected(self):
        with self.assertRaises(ValueError):
            build_package_inventory([],max_entries=0)


if __name__=="__main__":unittest.main()
