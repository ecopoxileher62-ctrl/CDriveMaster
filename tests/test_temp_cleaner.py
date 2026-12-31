import os, tempfile, time, unittest
from pathlib import Path
from cdrivemaster.analysis.temp_cleaner import (
    discover_temp_roots, preview_stale_temp_files, clean_stale_temp_files, CONFIRM_TOKEN
)

class TempCleanerTests(unittest.TestCase):
    def test_discovery_only_returns_standard_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            target=home/"AppData"/"Local"/"Temp"
            target.mkdir(parents=True)
            found=discover_temp_roots(env={},home=home)
            self.assertEqual(len(found),1)
            self.assertEqual(Path(found[0]["path"]),target)
    def test_preview_only_counts_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            old=root/"old.tmp"; old.write_bytes(b"a"*20)
            recent=root/"recent.tmp"; recent.write_bytes(b"b"*30)
            now=time.time()
            os.utime(old,(now-10*86400,now-10*86400))
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},now=now)
            self.assertEqual(preview["file_count"],1)
            self.assertEqual(preview["logical_bytes"],20)
            self.assertTrue(recent.exists())
    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"})
            with self.assertRaises(PermissionError):
                clean_stale_temp_files(preview)
    def test_clean_removes_only_listed_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            old=root/"old.tmp"; old.write_bytes(b"a"*20)
            recent=root/"recent.tmp"; recent.write_bytes(b"b"*30)
            now=time.time(); os.utime(old,(now-10*86400,now-10*86400))
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},now=now)
            result=clean_stale_temp_files(preview,CONFIRM_TOKEN,now=now)
            self.assertEqual(result["removed_file_count"],1)
            self.assertFalse(old.exists()); self.assertTrue(recent.exists())
            self.assertTrue(root.is_dir())
            self.assertIn("space_measurement", result)
            self.assertIn(result["space_measurement"]["status"], {"MEASURED", "UNVERIFIED"})
    def test_progress_callback_reports_each_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            now=time.time()
            for name in ("a.tmp", "b.tmp"):
                item=root/name
                item.write_bytes(b"x")
                os.utime(item,(now-10*86400,now-10*86400))
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},now=now)
            updates=[]
            result=clean_stale_temp_files(
                preview,CONFIRM_TOKEN,now=now,
                progress_callback=lambda payload: updates.append(payload),
            )
            self.assertEqual(result["removed_file_count"],2)
            self.assertEqual(len(updates),2)
            self.assertEqual(updates[-1]["processed"],2)
            self.assertEqual(updates[-1]["total"],2)
            self.assertEqual(updates[-1]["removed"],2)

    def test_progress_callback_failure_does_not_interrupt_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            now=time.time()
            item=root/"a.tmp"; item.write_bytes(b"x")
            os.utime(item,(now-10*86400,now-10*86400))
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},now=now)
            result=clean_stale_temp_files(
                preview,CONFIRM_TOKEN,now=now,
                progress_callback=lambda _payload: (_ for _ in ()).throw(RuntimeError("ui")),
            )
            self.assertEqual(result["removed_file_count"],1)
            self.assertFalse(item.exists())

    def test_changed_file_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            old=root/"old.tmp"; old.write_bytes(b"a")
            now=time.time(); os.utime(old,(now-10*86400,now-10*86400))
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},now=now)
            old.write_bytes(b"changed")
            result=clean_stale_temp_files(preview,CONFIRM_TOKEN,now=now)
            self.assertEqual(result["removed_file_count"],0)
            self.assertTrue(old.exists())
    def test_reparse_point_blocks_preview_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            target=root/"target"; target.write_text("x")
            link=root/"link"
            try: link.symlink_to(target)
            except OSError: self.skipTest("symlink unavailable")
            preview=preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"})
            self.assertGreater(preview["errors"],0)
            with self.assertRaises(RuntimeError):
                clean_stale_temp_files(preview,CONFIRM_TOKEN)
    def test_system_temp_requires_windows_and_admin(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            preview=preview_stale_temp_files({"path":str(root),"kind":"WINDOWS_TEMP"})
            with patch("cdrivemaster.analysis.temp_cleaner.os", SimpleNamespace(name="posix")):
                with self.assertRaises(OSError):
                    clean_stale_temp_files(preview,CONFIRM_TOKEN,admin_check=lambda:True)
            if os.name == "nt":
                with self.assertRaises(PermissionError):
                    clean_stale_temp_files(preview,CONFIRM_TOKEN,admin_check=lambda:False)
    def test_invalid_age_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Temp"; root.mkdir()
            with self.assertRaises(ValueError):
                preview_stale_temp_files({"path":str(root),"kind":"USER_TEMP"},min_age_days=0)

    def test_parent_link_replacement_does_not_delete_outside_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            root = base / "Temp"
            child = root / "child"
            child.mkdir(parents=True)
            outside = base / "outside"
            outside.mkdir()
            original, unrelated = child / "old.tmp", outside / "old.tmp"
            now = time.time()
            for item in (original, unrelated):
                item.write_bytes(b"x")
                os.utime(item, (now - 10*86400, now - 10*86400))
            preview = preview_stale_temp_files({"path": str(root), "kind": "USER_TEMP"}, now=now)
            child.rename(root / "saved")
            try:
                child.symlink_to(outside, target_is_directory=True)
            except OSError:
                self.skipTest("directory symlink unavailable")
            result = clean_stale_temp_files(preview, CONFIRM_TOKEN, now=now)
            self.assertEqual(result["removed_file_count"], 0)
            self.assertTrue(unrelated.exists())
            self.assertTrue((root / "saved" / "old.tmp").exists())

    def test_dotdot_candidate_cannot_escape_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            root = base / "Temp"
            root.mkdir()
            unrelated = base / "old.tmp"
            unrelated.write_bytes(b"x")
            now = time.time()
            os.utime(unrelated, (now - 10*86400, now - 10*86400))
            preview = preview_stale_temp_files({"path": str(root), "kind": "USER_TEMP"}, now=now)
            st = unrelated.stat()
            preview["candidates"] = [{"path": str(root / ".." / "old.tmp"),
                                      "size_bytes": st.st_size, "mtime": st.st_mtime}]
            result = clean_stale_temp_files(preview, CONFIRM_TOKEN, now=now)
            self.assertEqual(result["removed_file_count"], 0)
            self.assertTrue(unrelated.exists())

    def test_root_link_is_rejected_before_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            target = base / "other" / "Temp"
            target.mkdir(parents=True)
            root = base / "Temp"
            try:
                root.symlink_to(target, target_is_directory=True)
            except OSError:
                self.skipTest("directory symlink unavailable")
            with self.assertRaises(ValueError):
                preview_stale_temp_files({"path": str(root), "kind": "USER_TEMP"})

if __name__=="__main__": unittest.main()
