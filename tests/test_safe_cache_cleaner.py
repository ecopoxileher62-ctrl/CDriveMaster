import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from cdrivemaster.analysis.cache_cleaner import (
    preview_discovered_cache, clean_discovered_cache, CONFIRM_TOKEN
)

def free_reader(_path):
    return SimpleNamespace(free=1000)

class SafeCacheCleanerTests(unittest.TestCase):
    def fixture(self, root, app="Chrome Default Cache", category="browser_rebuildable_cache", name="Cache"):
        path=root/name
        path.mkdir()
        (path/"a.bin").write_bytes(b"a"*100)
        nested=path/"nested"; nested.mkdir()
        (nested/"b.bin").write_bytes(b"b"*200)
        return {"application":app,"category":category,"path":str(path),"risk":"MEDIUM"}

    def test_preview_is_read_only_and_counts_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp))
            report=preview_discovered_cache(profile)
            self.assertEqual(report["file_count"],2)
            self.assertEqual(report["logical_bytes"],300)
            self.assertTrue(Path(profile["path"]).exists())

    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp))
            with self.assertRaises(PermissionError):
                clean_discovered_cache(profile,process_checker=lambda:set(),free_space_reader=free_reader)

    def test_active_browser_blocks_cleaning(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp))
            with self.assertRaises(RuntimeError):
                clean_discovered_cache(profile,CONFIRM_TOKEN,process_checker=lambda:{"chrome.exe"},free_space_reader=free_reader)

    def test_clean_removes_contents_but_preserves_cache_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp))
            result=clean_discovered_cache(profile,CONFIRM_TOKEN,process_checker=lambda:set(),free_space_reader=free_reader)
            self.assertEqual(result["status"],"SUCCEEDED")
            self.assertTrue(Path(profile["path"]).is_dir())
            self.assertEqual(list(Path(profile["path"]).iterdir()),[])
            self.assertEqual(result["removed_logical_bytes"],300)
            self.assertEqual(result["actual_free_space_delta_bytes"],0)

    def test_unknown_category_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp),category="user_data")
            with self.assertRaises(ValueError):
                preview_discovered_cache(profile)

    def test_unapproved_directory_name_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp),name="Default")
            with self.assertRaises(ValueError):
                preview_discovered_cache(profile)

    def test_reparse_objects_block_whole_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp))
            link=Path(profile["path"])/"linked"
            try:
                link.symlink_to(Path(profile["path"])/"a.bin")
            except OSError:
                self.skipTest("symlink unavailable")
            preview=preview_discovered_cache(profile)
            self.assertGreater(preview["rejected_count"],0)
            with self.assertRaises(RuntimeError):
                clean_discovered_cache(profile,CONFIRM_TOKEN,process_checker=lambda:set(),free_space_reader=free_reader)

    def test_adobe_process_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=self.fixture(Path(tmp),app="Adobe Media Cache Files",category="regenerable_media_cache",name="Media Cache Files")
            with self.assertRaises(RuntimeError):
                clean_discovered_cache(profile,CONFIRM_TOKEN,process_checker=lambda:{"premiere.exe"},free_space_reader=free_reader)

if __name__=="__main__": unittest.main()
