import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from cdrivemaster.migration.application_adapters import run_chromium_isolated_cache_smoke

class ChromiumAdapterTests(unittest.TestCase):
    def fixture(self,root,name="chrome.exe"):
        src=root/"source"; dst=root/"target"; src.mkdir(); dst.mkdir()
        exe=root/name; exe.write_bytes(b"fake exe")
        return src,dst,exe,{"status":"STAGED_AND_VERIFIED","source":str(src),"staging_directory":str(dst)}
    def test_chrome_report_is_partial_and_probe_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root); calls=[]
            def runner(args,**kwargs):
                calls.append(args)
                if "--version" in args: return SimpleNamespace(returncode=0,stdout="Google Chrome 123",stderr="")
                cache_arg=next(x.split("=",1)[1] for x in args if x.startswith("--disk-cache-dir="))
                (Path(cache_arg)/"cache-entry").write_bytes(b"simulated chromium cache data")
                from cdrivemaster.migration.application_adapters import CACHE_PROBE_MARKER
                return SimpleNamespace(returncode=0,stdout=CACHE_PROBE_MARKER,stderr="")
            report=run_chromium_isolated_cache_smoke(result,str(exe),runner=runner,platform_is_windows=True)
            self.assertEqual(report["status"],"PARTIAL")
            self.assertFalse(report["production_data_validation"])
            self.assertFalse(report["real_profile_tested"])
            self.assertEqual(len(calls),2)
            self.assertEqual(list(dst.iterdir()),[])
    def test_edge_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root,"msedge.exe")
            def runner(args,**kwargs):
                if "--version" in args:
                    return SimpleNamespace(returncode=0,stdout="Microsoft Edge 123",stderr="")
                cache_arg=next(x.split("=",1)[1] for x in args if x.startswith("--disk-cache-dir="))
                (Path(cache_arg)/"cache-entry").write_bytes(b"simulated edge cache data")
                from cdrivemaster.migration.application_adapters import CACHE_PROBE_MARKER
                return SimpleNamespace(returncode=0,stdout=CACHE_PROBE_MARKER,stderr="")
            report=run_chromium_isolated_cache_smoke(result,str(exe),runner=runner,platform_is_windows=True)
            self.assertEqual(report["application_id"],"microsoft-edge")
    def test_non_windows_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root)
            with self.assertRaises(OSError):
                run_chromium_isolated_cache_smoke(result,str(exe),platform_is_windows=False)
    def test_firefox_exe_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root,"firefox.exe")
            with self.assertRaises(ValueError):
                run_chromium_isolated_cache_smoke(result,str(exe),platform_is_windows=True)
    def test_unverified_stage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root); result["status"]="COPY_FAILED"
            with self.assertRaises(ValueError):
                run_chromium_isolated_cache_smoke(result,str(exe),platform_is_windows=True)
    def test_version_failure_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src,dst,exe,result=self.fixture(root)
            def runner(*args,**kwargs): return SimpleNamespace(returncode=1,stdout="",stderr="failed")
            with self.assertRaises(RuntimeError):
                run_chromium_isolated_cache_smoke(result,str(exe),runner=runner,platform_is_windows=True)

if __name__=="__main__": unittest.main()
