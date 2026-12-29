import os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cdrivemaster.analysis.developer_cache import preview_developer_cache, clean_developer_cache, build_developer_cache_report, build_command_argv, CONFIRM_TOKEN

def fake_free(_path): return 1000

class DeveloperCacheTests(unittest.TestCase):
    def profile(self,root,app="npm cache"):
        path=root/"pkg-cache"; path.mkdir()
        (path/"entry").write_bytes(b"x"*128)
        return {"application":app,"category":"developer_package_cache","path":str(path)}
    def test_preview_is_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=self.profile(Path(tmp)); r=preview_developer_cache(p)
            self.assertEqual(r["logical_bytes"],128); self.assertTrue(Path(p["path"]).exists())
    def test_confirmation_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("cdrivemaster.analysis.developer_cache.shutil.which",return_value="tool.exe"):
                with self.assertRaises(PermissionError):
                    clean_developer_cache(self.profile(Path(tmp)),process_checker=lambda:[],free_space_reader=fake_free)
    def test_active_task_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("cdrivemaster.analysis.developer_cache.shutil.which",return_value="tool.exe"):
                with self.assertRaises(RuntimeError):
                    clean_developer_cache(self.profile(Path(tmp)),CONFIRM_TOKEN,process_checker=lambda:[{"pid":1}],free_space_reader=fake_free)
    def test_npm_uses_official_command_no_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=self.profile(Path(tmp)); calls=[]
            def runner(args,**kwargs):
                calls.append((args,kwargs)); return SimpleNamespace(returncode=0,stdout="cleaned",stderr="")
            with patch("cdrivemaster.analysis.developer_cache.shutil.which",return_value="C:/node/npm.cmd"):
                r=clean_developer_cache(p,CONFIRM_TOKEN,process_checker=lambda:[],runner=runner,free_space_reader=fake_free)
            self.assertEqual(r["status"],"SUCCEEDED")
            argv=calls[0][0]
            if os.name == "nt":
                # npm.cmd shims are launched through cmd.exe /d /s /c with a
                # fixed quoted command line; shell=False is still enforced.
                self.assertEqual(argv[1:4],["/d","/s","/c"])
                self.assertIn("npm.cmd",argv[4])
                self.assertIn("cache clean --force",argv[4])
            else:
                self.assertEqual(argv[1:],["cache","clean","--force"])
            self.assertFalse(calls[0][1]["shell"])
    def test_windows_cmd_shim_uses_explicit_cmd_without_shell(self):
        argv=build_command_argv(r"C:\\Node.js\\npm.cmd",["cache","clean","--force"],is_windows=True)
        self.assertEqual(argv[1:4],["/d","/s","/c"])
        self.assertIn("npm.cmd",argv[4])
        self.assertIn("cache clean --force",argv[4])

    def test_pip_uses_cache_purge(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=self.profile(Path(tmp),"pip cache")
            def runner(args,**kwargs):
                self.assertEqual(args[1:],["cache","purge"])
                return SimpleNamespace(returncode=0,stdout="removed",stderr="")
            with patch("cdrivemaster.analysis.developer_cache.shutil.which",return_value="pip.exe"):
                r=clean_developer_cache(p,CONFIRM_TOKEN,process_checker=lambda:[],runner=runner,free_space_reader=fake_free)
            self.assertEqual(r["status"],"SUCCEEDED")
    def test_unknown_tool_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError): preview_developer_cache(self.profile(Path(tmp),"unknown"))
    def test_wrong_category_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=self.profile(Path(tmp)); p["category"]="user_data"
            with self.assertRaises(ValueError): preview_developer_cache(p)
    def test_readonly_dashboard_inventory_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache=Path(tmp)/"npm"; cache.mkdir(); (cache/"x").write_bytes(b"abc")
            report=build_developer_cache_report({"NPM_CONFIG_CACHE":str(cache)})
            row=next(x for x in report["package_managers"] if x["tool"]=="npm")
            self.assertEqual(row["path_state"],"可访问")
            self.assertEqual(row["measurement"]["logical_bytes"],3)
            self.assertTrue(report["read_only"])

    def test_nonzero_exit_is_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=self.profile(Path(tmp))
            with patch("cdrivemaster.analysis.developer_cache.shutil.which",return_value="npm.exe"):
                r=clean_developer_cache(p,CONFIRM_TOKEN,process_checker=lambda:[],
                    runner=lambda *a,**k:SimpleNamespace(returncode=2,stdout="",stderr="failure"),
                    free_space_reader=fake_free)
            self.assertEqual(r["status"],"FAILED")
if __name__=="__main__": unittest.main()
