import tempfile, unittest, os, time
from pathlib import Path
from cdrivemaster.analysis.software_residue import build_software_residue_report

class SoftwareResidueTests(unittest.TestCase):
    def test_finds_large_old_unmapped_folder_as_manual_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Program Files"; root.mkdir()
            folder=root/"OldTool"; folder.mkdir()
            (folder/"payload.bin").write_bytes(b"x"*2048)
            old=time.time()-120*86400
            os.utime(folder,(old,old))
            report=build_software_residue_report(
                registry_apps=[], roots=[("Program Files",root)],
                min_bytes=1024,min_age_days=90,now=time.time()
            )
            self.assertEqual(report["candidate_folder_count"],1)
            self.assertFalse(report["cleanup_enabled"])
            self.assertFalse(report["unregistered_folder_candidates"][0]["execution_enabled"])
    def test_registered_install_location_is_not_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Program Files"; root.mkdir()
            folder=root/"KnownApp"; folder.mkdir()
            (folder/"payload.bin").write_bytes(b"x"*2048)
            old=time.time()-120*86400; os.utime(folder,(old,old))
            apps=[{"display_name":"Known","install_location":str(folder)}]
            report=build_software_residue_report(registry_apps=apps,roots=[("Program Files",root)],
                                                  min_bytes=1024,now=time.time())
            self.assertEqual(report["candidate_folder_count"],0)
    def test_missing_install_location_is_only_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing=Path(tmp)/"gone"
            report=build_software_residue_report(
                registry_apps=[{"display_name":"Gone","install_location":str(missing)}],
                roots=[],now=time.time()
            )
            self.assertEqual(len(report["stale_uninstall_entries"]),1)
            self.assertFalse(report["cleanup_enabled"])
    def test_recent_or_small_folder_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"Program Files"; root.mkdir()
            folder=root/"Recent"; folder.mkdir()
            (folder/"small.bin").write_bytes(b"x")
            report=build_software_residue_report(registry_apps=[],roots=[("PF",root)],
                                                  min_bytes=100,min_age_days=90,now=time.time())
            self.assertEqual(report["candidate_folder_count"],0)
    def test_symlink_root_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); real=root/"real"; real.mkdir(); link=root/"link"
            try: link.symlink_to(real, target_is_directory=True)
            except OSError: self.skipTest("symlink unavailable")
            report=build_software_residue_report(registry_apps=[],roots=[("link",link)],
                                                  min_bytes=1,now=time.time())
            self.assertEqual(report["candidate_folder_count"],0)
            self.assertTrue(report["issues"])
    def test_invalid_threshold_rejected(self):
        with self.assertRaises(ValueError):
            build_software_residue_report(registry_apps=[],roots=[],min_age_days=0)

if __name__=="__main__": unittest.main()
