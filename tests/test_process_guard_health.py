import tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
from cdrivemaster.migration.process_guard import check_directory_in_use
from cdrivemaster.migration.health import verify_junction_readonly, verify_junction_write_probe

class FakePsutil:
    class AccessDenied(Exception): pass
    class NoSuchProcess(Exception): pass
    class ZombieProcess(Exception): pass
    def __init__(self, infos): self.infos = infos
    def process_iter(self, **kwargs):
        out=[]
        for info in self.infos:
            p=Mock()
            p.info=info
            out.append(p)
        return out

class ProcessGuardTests(unittest.TestCase):
    def test_no_match_is_safe(self):
        with tempfile.TemporaryDirectory() as t:
            result=check_directory_in_use(t, FakePsutil([{"pid":1,"name":"idle","exe":None,"cmdline":[],"open_files":[]}]))
            self.assertEqual(result["status"],"NO_MATCHING_PROCESS")
            self.assertTrue(result["safe_to_switch"])
    def test_open_file_blocks_switch(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/"data.db"; f.write_text("x")
            result=check_directory_in_use(t, FakePsutil([{"pid":22,"name":"app","exe":None,"cmdline":[],"open_files":[str(f)]}]))
            self.assertEqual(result["status"],"IN_USE")
            self.assertFalse(result["safe_to_switch"])
    def test_inaccessible_process_fails_closed(self):
        class BadPsutil(FakePsutil):
            def process_iter(self, **kwargs):
                raise RuntimeError("access denied")
        with tempfile.TemporaryDirectory() as t:
            result=check_directory_in_use(t, BadPsutil([]))
            self.assertEqual(result["status"],"UNKNOWN")
            self.assertFalse(result["safe_to_switch"])

class JunctionHealthTests(unittest.TestCase):
    def test_write_probe_requires_confirmation(self):
        with self.assertRaises(PermissionError):
            verify_junction_write_probe("x","y")
    def test_readonly_verification_does_not_mutate(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t); link=p/"link"; target=p/"target"
            link.mkdir(); target.mkdir()
            result=verify_junction_readonly(str(link),str(target))
            self.assertIn(result["status"],{"UNSUPPORTED_PLATFORM","TARGET_MISMATCH","VERIFIED"})
            self.assertEqual(list(link.iterdir()),[])

if __name__ == "__main__": unittest.main()
