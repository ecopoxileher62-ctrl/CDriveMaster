import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support_paths import clean_temp_dir
from cdrivemaster.analysis.ntfs_compression import (
    build_ntfs_compression_plan, execute_ntfs_compression, CONFIRM_TOKEN
)

class NtfsCompressionTests(unittest.TestCase):
    def test_plan_only_selects_allowlisted_text_files(self):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            work.mkdir(parents=True)
            (work/"notes.txt").write_text("hello",encoding="utf-8")
            (work/"archive.zip").write_bytes(b"zip")
            (work/"data.db").write_bytes(b"db")
            report=build_ntfs_compression_plan(work,user_profile=profile)
            self.assertEqual(report["candidate_count"],1)
            self.assertEqual(Path(report["candidates"][0]["path"]).name,"notes.txt")
            self.assertTrue(report["read_only"])
            self.assertFalse(report["execution_performed"])

    def test_rejects_user_profile_root_and_outside_path(self):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            profile.mkdir()
            outside=Path(t)/"outside"
            outside.mkdir()
            with self.assertRaises(ValueError):
                build_ntfs_compression_plan(profile,user_profile=profile)
            with self.assertRaises(ValueError):
                build_ntfs_compression_plan(outside,user_profile=profile)

    def test_protected_nested_directory_is_skipped(self):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            (work/"Documents").mkdir(parents=True)
            (work/"Documents"/"private.txt").write_text("private")
            (work/"public.txt").write_text("public")
            report=build_ntfs_compression_plan(work,user_profile=profile)
            self.assertEqual(report["candidate_count"],1)
            self.assertEqual(Path(report["candidates"][0]["path"]).name,"public.txt")

    def test_execution_requires_exact_confirmation(self):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            work.mkdir(parents=True)
            f=work/"a.txt"
            f.write_text("abc")
            plan=build_ntfs_compression_plan(work,user_profile=profile)
            with self.assertRaises(PermissionError):
                execute_ntfs_compression(plan,[str(f)],"yes",user_profile=profile)

    @patch("cdrivemaster.analysis.ntfs_compression._is_windows", return_value=False)
    def test_non_windows_execution_blocked(self,_mock):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            work.mkdir(parents=True)
            f=work/"a.txt"
            f.write_text("abc")
            plan=build_ntfs_compression_plan(work,user_profile=profile)
            with self.assertRaises(OSError):
                execute_ntfs_compression(plan,[str(f)],CONFIRM_TOKEN,user_profile=profile)

    @patch("cdrivemaster.analysis.ntfs_compression._is_windows", return_value=True)
    @patch("cdrivemaster.analysis.ntfs_compression.shutil.disk_usage")
    def test_execution_uses_fixed_compact_and_shell_false(self,disk_usage,_mock):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            work.mkdir(parents=True)
            f=work/"a.txt"
            f.write_text("abc")
            plan=build_ntfs_compression_plan(work,user_profile=profile)
            disk_usage.side_effect=[Mock(free=1000),Mock(free=1100)]
            runner=Mock(return_value=Mock(returncode=0,stdout="compressed",stderr=""))
            result=execute_ntfs_compression(
                plan,[str(f)],CONFIRM_TOKEN,runner=runner,user_profile=profile
            )
            self.assertEqual(result["status"],"SUCCEEDED")
            self.assertEqual(result["volume_free_delta_bytes"],100)
            self.assertFalse(runner.call_args.kwargs["shell"])
            self.assertEqual(runner.call_args.args[0][1:3],["/c","/q"])

    @patch("cdrivemaster.analysis.ntfs_compression._is_windows", return_value=True)
    def test_plan_drift_blocks_execution(self,_mock):
        with clean_temp_dir() as t:
            profile=Path(t)/"profile"
            work=profile/"Work"
            work.mkdir(parents=True)
            f=work/"a.txt"
            f.write_text("abc")
            plan=build_ntfs_compression_plan(work,user_profile=profile)
            f.write_text("changed size")
            with self.assertRaises(ValueError):
                execute_ntfs_compression(plan,[str(f)],CONFIRM_TOKEN,user_profile=profile)

if __name__=="__main__": unittest.main()
